"""Categories (backend/categories.yaml) and the rule engine that assigns them.

A rule sees only what the bank wrote about the counterparty: the channel, plus the cleaned name and
VPA of a UPI/IMPS/NEFT/RTGS row, or the whole cleaned narration of any other row (interest, charges,
NACH mandates, sweeps). Free-text notes never decide a category (F5). Categories are tried top to
bottom and the first match wins. Manual choices never reach this module: services.categories keeps
them out of a re-run, and the repo refuses to overwrite them.
"""

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from app.narration import CHANNELS, RAILS, Narration

CATEGORIES_FILE = Path(__file__).resolve().parents[1] / "categories.yaml"
KINDS = ("income", "expense", "transfer", "investment")
# The side a kind can be on: income is never a debit, spend never a credit (refunds are separate).
_SIDES = {"income": ("credit",), "expense": ("debit",), "transfer": ("debit", "credit"),
          "investment": ("debit", "credit")}
_FIELDS = {"key", "label", "kind", "keywords", "channels", "exclude_from_spend"}
_TOP = {"categories", "refund_category"}
_KEY = re.compile(r"[a-z][a-z0-9_]*")


class CategoryFileError(ValueError):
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
class Categories:
    items: tuple[Category, ...]
    refund_key: str | None = None  # a credit from a counterparty that matches an expense category

    def get(self, key: str) -> Category | None:
        return next((c for c in self.items if c.key == key), None)


def words(text: str) -> str:
    """Lower case, letters and digits, single spaces: the form keywords and narrations are compared in."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


# ---------------- the file ----------------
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
    if not keywords and not channels:
        raise ValueError("needs keywords or channels")
    exclude = raw.get("exclude_from_spend", False)
    if not isinstance(exclude, bool):
        raise ValueError("exclude_from_spend must be true or false")
    return Category(key, label.strip(), kind, tuple(keywords), tuple(channels), exclude)


def parse_categories(text: str, source: str = "categories.yaml") -> Categories:
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise CategoryFileError(f"{source}: not valid YAML ({e})") from e
    if not isinstance(raw, dict):
        raise CategoryFileError(f"{source}: expected 'categories:' at the top")
    unknown = sorted(str(k) for k in raw if k not in _TOP)
    if unknown:
        raise CategoryFileError(f"{source}: unknown top-level field '{unknown[0]}'")
    entries = raw.get("categories")
    if not isinstance(entries, list):
        raise CategoryFileError(f"{source}: categories must be a list")
    if not entries:
        raise CategoryFileError(f"{source}: no categories")
    items: list[Category] = []
    seen: dict[str, str] = {}
    for i, e in enumerate(entries, 1):
        label = f"category {i}" + (f" '{e['key']}'" if isinstance(e, dict) and "key" in e else "")
        try:
            c = _category(e, seen)
        except ValueError as err:
            raise CategoryFileError(f"{source}: {label}: {err}") from None
        if any(x.key == c.key for x in items):
            raise CategoryFileError(f"{source}: {label}: duplicate key")
        items.append(c)
    cats = Categories(tuple(items), raw.get("refund_category"))
    if cats.refund_key is not None:
        refund = cats.get(cats.refund_key)
        if refund is None:
            raise CategoryFileError(f"{source}: refund_category '{cats.refund_key}' is not a category")
        if refund.kind != "income":
            raise CategoryFileError(f"{source}: refund_category '{cats.refund_key}' must be an income category")
    return cats


def load_categories(path: Path | None = None) -> Categories:
    path = path or CATEGORIES_FILE
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise CategoryFileError(f"{path.name}: file not found") from None
    return parse_categories(text, path.name)


_active: Categories | None = None


def active_categories() -> Categories:
    """The categories in force: read from the file on first use, replaced only by a good reload."""
    global _active
    if _active is None:
        _active = load_categories()
    return _active


def set_active(cats: Categories) -> None:
    global _active
    _active = cats


# ---------------- the rules ----------------
def _subject(n: Narration) -> str:
    """What a keyword may match: on a rail, the counterparty (name and VPA handle), never the note."""
    if n.channel in RAILS:
        handle = n.vpa.partition("@")[0] if n.vpa else ""
        return f" {words(f'{n.name or ''} {handle}')} "
    return f" {words(n.text)} "


def _matches(c: Category, channel: str | None, subject: str) -> bool:
    return (channel is not None and channel in c.channels) or any(f" {k} " in subject for k in c.keywords)


def categorize(n: Narration, direction: str, cats: Categories) -> tuple[str | None, str]:
    """(category key, 'rule') for a debit or credit row, or (None, 'none') when no rule matches."""
    subject = _subject(n)
    for c in cats.items:
        if direction in _SIDES[c.kind] and _matches(c, n.channel, subject):
            return c.key, "rule"
    if direction == "credit" and cats.refund_key is not None and any(
            c.kind == "expense" and _matches(c, n.channel, subject) for c in cats.items):
        return cats.refund_key, "rule"  # money back from a merchant
    return None, "none"
