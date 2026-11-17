"""Categories (backend/categories.yaml) and the rule engine that assigns them.

A rule sees only what the bank wrote about the counterparty: the channel, plus the cleaned name and
VPA of a UPI/IMPS/NEFT/RTGS row, or the whole cleaned narration of any other row (interest, charges,
NACH mandates, sweeps). Free-text notes never decide a category. Categories are tried top to
bottom and the first match wins. Manual choices never reach this module: services.categories keeps
them out of a re-run, and the repo refuses to overwrite them.
"""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import yaml

from app.narration import CHANNELS, RAILS, Narration
from app.rules_file import FileProblem, RulesFileError, read_rules

log = logging.getLogger(__name__)

CATEGORIES_FILE = Path(__file__).resolve().parents[1] / "categories.yaml"
KINDS = ("income", "expense", "transfer", "investment")
# The side a kind can be on: income is never a debit, spend never a credit (refunds are separate).
_SIDES = {"income": ("credit",), "expense": ("debit",), "transfer": ("debit", "credit"),
          "investment": ("debit", "credit")}
_FIELDS = {"key", "label", "kind", "keywords", "channels", "exclude_from_spend"}
_TOP = {"categories", "refund_category"}
_KEY = re.compile(r"[a-z][a-z0-9_]*")


class CategoryFileError(RulesFileError):
    """categories.yaml is unreadable or breaks a rule. The message names the file and the entry."""


@dataclass(frozen=True)
class Category:
    key: str
    label: str
    kind: str  # income | expense | transfer | investment
    keywords: tuple[str, ...] = ()  # normalised by words()
    channels: tuple[str, ...] = ()  # any row on these channels matches
    exclude_from_spend: bool = False


@dataclass(frozen=True)
class Rule:
    """A category with its keywords split for matching: a one-word keyword is looked up among the row's words,
    a phrase is searched for in the row's text."""
    category: Category
    singles: frozenset[str]
    phrases: tuple[str, ...]  # each with a space either side, as the row's text has


@dataclass(frozen=True)
class Categories:
    items: tuple[Category, ...]
    refund_key: str | None = None  # a credit from a counterparty that matches an expense category

    def get(self, key: str) -> Category | None:
        return next((c for c in self.items if c.key == key), None)

    @cached_property
    def rules(self) -> tuple[Rule, ...]:
        return tuple(Rule(c, frozenset(k for k in c.keywords if k and " " not in k),
                          tuple(f" {k} " for k in c.keywords if not k or " " in k)) for c in self.items)

    @cached_property
    def phrase_search(self) -> Callable[[str], object] | None:
        """One search for any phrase of any category: a row it does not match needs no per-category phrase scan."""
        every = sorted({p for r in self.rules for p in r.phrases}, key=len, reverse=True)
        return re.compile("|".join(map(re.escape, every))).search if every else None


def words(text: str) -> str:
    """Lower case, letters and digits, single spaces: the form keywords and narrations are compared in."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def _str_list(value: object, what: str) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"{what} must be a list")
    if not value:
        raise ValueError(f"{what} must not be empty")
    out: list[str] = []
    for i, v in enumerate(value, 1):
        if not isinstance(v, str):
            raise ValueError(f"{what[:-1]} {i} must be text")
        out.append(v)
    return out


def _category(raw: object, seen: dict[str, str]) -> Category:
    """One entry. `seen` maps each keyword already used to its category, so none is dead."""
    if not isinstance(raw, dict):
        raise ValueError("must be a mapping")
    unknown = sorted(str(k) for k in raw if k not in _FIELDS)
    if unknown:
        raise ValueError(f"unknown field '{unknown[0]}'")
    key, label, kind = raw.get("key"), raw.get("label"), raw.get("kind")
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        raise ValueError("key must be lower-case letters, digits and _")
    if not isinstance(label, str) or not label.strip():
        raise ValueError("label must not be blank")
    if kind not in KINDS:
        raise ValueError(f"unknown kind '{kind}' (use {', '.join(KINDS)})")
    keywords: list[str] = []
    for i, k in enumerate(_str_list(raw["keywords"], "keywords") if "keywords" in raw else [], 1):
        kw = words(k)
        if not kw:
            raise ValueError(f"keyword {i} has no letters or digits")
        if kw in seen:
            raise ValueError(f"keyword '{kw}' is already in '{seen[kw]}'")
        seen[kw] = key
        keywords.append(kw)
    channels = _str_list(raw["channels"], "channels") if "channels" in raw else []
    bad = [c for c in channels if c not in CHANNELS]
    if bad:
        raise ValueError(f"unknown channel '{bad[0]}' (use {', '.join(CHANNELS)})")
    exclude = raw.get("exclude_from_spend", False)
    if not isinstance(exclude, bool):
        raise ValueError("exclude_from_spend must be true or false")
    return Category(key, label.strip(), kind, tuple(keywords), tuple(channels), exclude)


def _entry_lines(text: str) -> list[int]:
    """The 1-based line each entry of `categories:` starts on, for error messages."""
    try:
        root = yaml.compose(text)
    except yaml.YAMLError:
        return []
    if isinstance(root, yaml.MappingNode):
        for key, value in root.value:
            if key.value == "categories" and isinstance(value, yaml.SequenceNode):
                return [item.start_mark.line + 1 for item in value.value]
    return []


def parse_categories(text: str, source: str = "categories.yaml") -> Categories:
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        raise CategoryFileError(source, f"not valid YAML ({e})", mark.line + 1 if mark else None) from e
    if not isinstance(raw, dict):
        raise CategoryFileError(source, "expected 'categories:' at the top")
    unknown = sorted(str(k) for k in raw if k not in _TOP)
    if unknown:
        raise CategoryFileError(source, f"unknown top-level field '{unknown[0]}'")
    entries = raw.get("categories")
    if not isinstance(entries, list):
        raise CategoryFileError(source, "categories must be a list")
    if not entries:
        raise CategoryFileError(source, "no categories")
    lines = _entry_lines(text)
    items: list[Category] = []
    seen: dict[str, str] = {}
    for i, e in enumerate(entries, 1):
        label = f"category {i}" + (f" '{e['key']}'" if isinstance(e, dict) and "key" in e else "")
        try:
            c = _category(e, seen)
        except ValueError as err:
            raise CategoryFileError(source, f"{label}: {err}", lines[i - 1] if i <= len(lines) else None) from None
        if any(x.key == c.key for x in items):
            raise CategoryFileError(source, f"{label}: duplicate key", lines[i - 1] if i <= len(lines) else None)
        items.append(c)
    cats = Categories(tuple(items), raw.get("refund_category"))
    if cats.refund_key is not None:
        refund = cats.get(cats.refund_key)
        if refund is None:
            raise CategoryFileError(source, f"refund_category '{cats.refund_key}' is not a category")
        if refund.kind != "income":
            raise CategoryFileError(source, f"refund_category '{cats.refund_key}' must be an income category")
    return cats


def read_categories(path: Path | None = None) -> Categories | FileProblem:
    """The categories in the file, or the problem with it (and its line). Never raises for a bad file."""
    return read_rules(path or CATEGORIES_FILE, parse_categories)


def load_categories(path: Path | None = None) -> Categories:
    got = read_categories(path)
    if isinstance(got, FileProblem):
        raise CategoryFileError(got.source, got.detail, got.line)
    return got


_active: Categories | None = None
_problem: FileProblem | None = None


def active_categories() -> Categories:
    """The categories in force: read from the file on first use, replaced only by a good reload. A file
    that cannot be used is set aside: no rules run (new rows stay untagged, manual categories are
    kept) and `categories_problem()` says why, until a good reload."""
    global _active, _problem
    if _active is None:
        got = read_categories()
        if isinstance(got, FileProblem):
            log.warning("%s. Running without its rules until it is fixed and reloaded.", got.text())
            _problem, _active = got, Categories(())
        else:
            _active = got
    return _active


def categories_problem() -> FileProblem | None:
    """Why the file was set aside at startup, or None when its rules are in force."""
    active_categories()
    return _problem


def set_active(cats: Categories) -> None:
    global _active, _problem
    _active, _problem = cats, None


def _subject(n: Narration) -> str:
    """What a keyword may match: on a rail, the counterparty (name and VPA handle), never the note."""
    if n.channel in RAILS:
        handle = n.vpa.partition("@")[0] if n.vpa else ""
        return f" {words(f'{n.name or ''} {handle}')} "
    return f" {words(n.text)} "


def subject_words(n: Narration) -> set[str]:
    """The words a one-word keyword can match on this row."""
    return set(_subject(n).split())


def _matches(r: Rule, channel: str | None, subject: str, tokens: frozenset[str], phrased: bool) -> bool:
    return ((channel is not None and channel in r.category.channels)
            or not r.singles.isdisjoint(tokens) or (phrased and any(p in subject for p in r.phrases)))


SELF_TRANSFER = "self_transfer"
# What the rules say about a bank transfer before the user confirms it as their own: nothing, or "money sent to
# another person" (Fund transfers). Any other rule category is more specific than a transfer, and is kept.
UNCONFIRMED_TRANSFER = (None, "fund_transfers")


def confirmed_transfer_category(key: str | None, cats: Categories) -> str | None:
    """The category for a row that the rules gave `key` and that is a leg of a confirmed transfer. A file with no
    Self transfer category leaves it as it is."""
    return SELF_TRANSFER if key in UNCONFIRMED_TRANSFER and cats.get(SELF_TRANSFER) else key


def categorize(n: Narration, direction: str, cats: Categories) -> tuple[str | None, str]:
    """(category key, 'rule') for a debit or credit row, or (None, 'none') when no rule matches."""
    subject = _subject(n)
    tokens = frozenset(subject.split())
    search = cats.phrase_search
    phrased = search is not None and search(subject) is not None
    for r in cats.rules:
        if direction in _SIDES[r.category.kind] and _matches(r, n.channel, subject, tokens, phrased):
            return r.category.key, "rule"
    # Money back from a merchant: its name is in an expense category. A category that takes a whole channel says
    # nothing about the merchant, so a bank-transfer credit is not a refund.
    if direction == "credit" and cats.refund_key is not None and any(
            r.category.kind == "expense" and _matches(r, None, subject, tokens, phrased) for r in cats.rules):
        return cats.refund_key, "rule"
    return None, "none"
