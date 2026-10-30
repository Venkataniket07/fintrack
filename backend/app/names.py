"""How close two names are, for telling whether two payees may be the same person, shop or bank.

Pure functions. A fit is only a reason to ask the user; nothing here decides that two payees are one.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations

from app.categorize import words

# "Kumari" is left out: it is a surname as often as a title.
_TITLES = frozenset({"mr", "mrs", "ms", "miss", "smt", "shri", "sri", "shree", "dr", "prof"})
_MIN_TYPO_LETTERS = 6  # one wrong letter in "Asha" is another name; in "Ravina" it is a typo


def normalise(name: str) -> str:
    """Lower case with single spaces, dots and dashes as spaces, and titles removed from either end."""
    parts = words(name).split()
    while parts and parts[0] in _TITLES:
        parts.pop(0)
    while parts and parts[-1] in _TITLES:
        parts.pop()
    return " ".join(parts)


def _stands_for(a: str, b: str) -> bool:
    return a == b or (len(a) == 1 and b.startswith(a)) or (len(b) == 1 and a.startswith(b))


def _initials_fit(a: list[str], b: list[str]) -> bool:
    """Each word of `a` stands for its own word of `b`, whatever the order. A full word must be shared, so
    "R K" does not fit every pair of initials."""
    if len(a) != len(b) or not any(len(w) > 1 and w in b for w in a):
        return False

    def assign(i: int, free: list[str]) -> bool:
        if i == len(a):
            return True
        return any(_stands_for(a[i], w) and assign(i + 1, free[:j] + free[j + 1:]) for j, w in enumerate(free))

    return assign(0, b)


def _one_typo(a: str, b: str) -> bool:
    """One letter wrong, missing, extra or swapped with its neighbour, in names of enough letters."""
    if min(len(a.replace(" ", "")), len(b.replace(" ", ""))) < _MIN_TYPO_LETTERS or abs(len(a) - len(b)) > 1:
        return False
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    rest_a, rest_b = a[i:], b[i:]
    if len(a) == len(b):
        return rest_a[1:] == rest_b[1:] or (rest_a[:2] == rest_b[1::-1] and rest_a[2:] == rest_b[2:])
    longer, shorter = (rest_a, rest_b) if len(a) > len(b) else (rest_b, rest_a)
    return longer[1:] == shorter


def fit(a: str, b: str) -> int | None:
    """1 the same name; 2 the same words in another order, initials that fit, or one typo; 3 only the first
    name shared; None when they do not fit. A blank name fits nothing."""
    na, nb = normalise(a), normalise(b)
    if not na or not nb:
        return None
    if na == nb:
        return 1
    wa, wb = na.split(), nb.split()
    if sorted(wa) == sorted(wb) or _initials_fit(wa, wb) or _one_typo(na, nb):
        return 2
    if len(wa[0]) > 1 and wa[0] == wb[0]:
        return 3
    return None


# Level 3 (only the first name shared) is too weak to ask the user about; the user's own party never pairs.
_SHOWN_LEVELS = (1, 2)
_MERGEABLE_KINDS = ("person", "merchant", "institution")


@dataclass(frozen=True)
class Candidate:
    id: int
    kind: str  # person | merchant | institution | self
    name: str


@dataclass(frozen=True)
class Pair:
    low_id: int  # the smaller id of the two
    high_id: int
    kind: str
    level: int  # 1 the same name; 2 reordered, initials or a typo
    low_name: str  # as stored, for showing both sides
    high_name: str


def suggest_pairs(parties: Sequence[Candidate]) -> list[Pair]:
    """Pairs of the same kind that may be one: level 1 first, then 2, by name. Every pair is listed once. A reason to
    ask the user, nothing more. Each kind is compared with itself, so the work grows with the square of the largest
    kind."""
    found: list[Pair] = []
    for kind in _MERGEABLE_KINDS:
        of_kind = sorted((p for p in parties if p.kind == kind), key=lambda p: p.id)
        for a, b in combinations(of_kind, 2):
            level = fit(a.name, b.name)
            if level in _SHOWN_LEVELS:
                found.append(Pair(a.id, b.id, kind, level, a.name, b.name))
    return sorted(found, key=lambda p: (p.level, normalise(p.low_name), p.low_id, p.high_id))
