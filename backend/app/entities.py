"""The known-business list (backend/entities.yaml): businesses that pay or are paid under many UPI IDs.

Each entry names one business and the clues that identify it on a row: wildcards for the part of the UPI ID before
"@", whole words of the payee name, and other names. The file is edited by hand, so it is read through the safe
loader: a mistake sets the whole list aside and logs why, and the app runs without it.
"""

import logging
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from app.categorize import words
from app.rules_file import FileProblem, RulesFileError, read_rules

log = logging.getLogger(__name__)

ENTITIES_FILE = Path(__file__).resolve().parents[1] / "entities.yaml"
TYPES = ("merchant", "institution", "exam_body")
MIN_PATTERN_LETTERS = 4  # a shorter pattern ("swi*") catches people
_FIELDS = {"key", "name", "type", "vpa_patterns", "keywords", "aliases"}
_KEY = re.compile(r"[a-z][a-z0-9_]*")
_PATTERN = re.compile(r"[a-z0-9._*-]+")


class EntityFileError(RulesFileError):
    """entities.yaml is unreadable or breaks a rule. The message names the file and the entry."""


@dataclass(frozen=True)
class Entity:
    key: str
    name: str
    type: str  # merchant | institution | exam_body
    vpa_patterns: tuple[str, ...] = ()  # lower case, `*` matches any run; the part before "@"
    keywords: tuple[str, ...] = ()  # normalised by categorize.words()
    aliases: tuple[str, ...] = ()  # other names of the business, normalised the same way


@dataclass(frozen=True)
class Entities:
    items: tuple[Entity, ...]


def _terms(raw: dict[object, object], field: str, seen: dict[str, str], key: str, one: str) -> list[str]:
    """The checked terms of a list field. `seen` maps each term already used to its business, so none is dead."""
    if field not in raw:
        return []
    value = raw[field]
    if not isinstance(value, list):
        raise ValueError(f"{field} must be a list")
    if not value:
        raise ValueError(f"{field} must not be empty")
    out: list[str] = []
    for i, v in enumerate(value, 1):
        if not isinstance(v, str):
            raise ValueError(f"{one} {i} must be text")
        term = _pattern(v) if field == "vpa_patterns" else words(v)
        if not term:
            raise ValueError(f"{one} {i} has no letters or digits")
        if term in seen:
            raise ValueError(f"{one} '{term}' is already in '{seen[term]}'")
        seen[term] = key
        out.append(term)
    return out


def _pattern(text: str) -> str:
    p = text.strip().lower()
    if not p or not _PATTERN.fullmatch(p):
        raise ValueError(f"pattern '{text}' may hold only letters, digits, . _ - and * (the part before the @)")
    if sum(c.isalpha() for c in p) < MIN_PATTERN_LETTERS:
        raise ValueError(f"pattern '{text}' needs at least {MIN_PATTERN_LETTERS} letters")
    return p


def _entity(raw: object, seen: dict[str, dict[str, str]]) -> Entity:
    if not isinstance(raw, dict):
        raise ValueError("must be a mapping")
    unknown = sorted(str(k) for k in raw if k not in _FIELDS)
    if unknown:
        raise ValueError(f"unknown field '{unknown[0]}'")
    key, name, kind = raw.get("key"), raw.get("name"), raw.get("type")
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        raise ValueError("key must be lower-case letters, digits and _")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("name must not be blank")
    if kind not in TYPES:
        raise ValueError(f"unknown type '{kind}' (use {', '.join(TYPES)})")
    return Entity(key, " ".join(name.split()), kind,
                  tuple(_terms(raw, "vpa_patterns", seen["vpa_patterns"], key, "pattern")),
                  tuple(_terms(raw, "keywords", seen["keywords"], key, "keyword")),
                  tuple(_terms(raw, "aliases", seen["aliases"], key, "alias")))


def _entry_lines(text: str) -> list[int]:
    """The 1-based line each entry of `entities:` starts on, for error messages."""
    try:
        root = yaml.compose(text)
    except yaml.YAMLError:
        return []
    if isinstance(root, yaml.MappingNode):
        for key, value in root.value:
            if key.value == "entities" and isinstance(value, yaml.SequenceNode):
                return [item.start_mark.line + 1 for item in value.value]
    return []


def parse_entities(text: str, source: str = "entities.yaml") -> Entities:
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        raise EntityFileError(source, f"not valid YAML ({e})", mark.line + 1 if mark else None) from e
    if not isinstance(raw, dict):
        raise EntityFileError(source, "expected 'entities:' at the top")
    unknown = sorted(str(k) for k in raw if k != "entities")
    if unknown:
        raise EntityFileError(source, f"unknown top-level field '{unknown[0]}'")
    entries = raw.get("entities")
    if not isinstance(entries, list):
        raise EntityFileError(source, "entities must be a list")
    if not entries:
        raise EntityFileError(source, "no businesses")
    lines = _entry_lines(text)
    items: list[Entity] = []
    seen: dict[str, dict[str, str]] = {"vpa_patterns": {}, "keywords": {}, "aliases": {}}
    for i, e in enumerate(entries, 1):
        label = f"business {i}" + (f" '{e['key']}'" if isinstance(e, dict) and "key" in e else "")
        line = lines[i - 1] if i <= len(lines) else None
        try:
            item = _entity(e, seen)
        except ValueError as err:
            raise EntityFileError(source, f"{label}: {err}", line) from None
        if any(x.key == item.key for x in items):
            raise EntityFileError(source, f"{label}: duplicate key", line)
        items.append(item)
    return Entities(tuple(items))


def read_entities(path: Path | None = None) -> Entities | FileProblem:
    """The businesses in the file, or the problem with it (and its line). Never raises for a bad file."""
    return read_rules(path or ENTITIES_FILE, parse_entities)


_active: Entities | None = None
_problem: FileProblem | None = None


def active_entities() -> Entities:
    """The businesses in force, read from the file on first use. A file that cannot be used is set aside: no
    business is recognised (rows resolve by their own clues, as before) and `entities_problem()` says why."""
    global _active, _problem
    if _active is None:
        got = read_entities()
        if isinstance(got, FileProblem):
            log.warning("%s. Running without the known-business list until it is fixed and the app restarted.",
                        got.text())
            _problem, _active = got, Entities(())
        else:
            _active = got
    return _active


def entities_problem() -> FileProblem | None:
    """Why the file was set aside, or None when its businesses are in force."""
    active_entities()
    return _problem
