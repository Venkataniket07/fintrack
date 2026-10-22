"""Which dates an account's statements cover, and where they do not. Pure: dates are ISO text, money is
integer paise, and nothing here reads the database.

Statements are laid on a calendar. Ones that meet or overlap make one range; dates between two ranges are
a gap. Where two statements meet, the closing balance of the one should be the opening balance of the
next: if not, something is missing or was entered twice (a jump). Across a gap the same comparison tells
whether anything moved: equal balances mean the gap held no transactions.
"""

from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class Span:
    import_id: int
    period_from: str
    period_to: str
    opening_paise: int | None  # None when the statement does not give it
    closing_paise: int | None


@dataclass(frozen=True)
class Range:
    period_from: str
    period_to: str


@dataclass(frozen=True)
class Gap:
    period_from: str  # the first date no statement covers
    period_to: str  # the last
    days: int
    closing_paise: int | None  # closing balance of the statement before the gap
    opening_paise: int | None  # opening balance of the one after it
    balances_match: bool | None  # True: nothing moved across the gap; None: a balance is unknown


@dataclass(frozen=True)
class Jump:
    previous_import_id: int
    next_import_id: int
    previous_to: str
    next_from: str
    closing_paise: int
    opening_paise: int


@dataclass(frozen=True)
class Coverage:
    ranges: tuple[Range, ...]
    gaps: tuple[Gap, ...]
    jumps: tuple[Jump, ...]


def _day(text: str) -> date:
    return date.fromisoformat(text)


def build(spans: list[Span]) -> Coverage:
    ordered = sorted(spans, key=lambda s: (s.period_from, s.period_to, s.import_id))
    if not ordered:
        return Coverage((), (), ())
    ranges: list[Range] = []
    gaps: list[Gap] = []
    jumps: list[Jump] = []
    start = ordered[0].period_from
    tail = ordered[0]  # the statement that reaches furthest so far: the next one is compared with it
    for s in ordered[1:]:
        after = _day(tail.period_to) + timedelta(days=1)
        if _day(s.period_from) > after:
            ranges.append(Range(start, tail.period_to))
            first_missing, last_missing = after, _day(s.period_from) - timedelta(days=1)
            match = None if tail.closing_paise is None or s.opening_paise is None else tail.closing_paise == s.opening_paise
            gaps.append(Gap(first_missing.isoformat(), last_missing.isoformat(), (last_missing - first_missing).days + 1,
                            tail.closing_paise, s.opening_paise, match))
            start = s.period_from
        elif (_day(s.period_from) == after and tail.closing_paise is not None and s.opening_paise is not None
              and tail.closing_paise != s.opening_paise):
            jumps.append(Jump(tail.import_id, s.import_id, tail.period_to, s.period_from, tail.closing_paise,
                              s.opening_paise))
        if s.period_to > tail.period_to:
            tail = s
    ranges.append(Range(start, tail.period_to))
    return Coverage(tuple(ranges), tuple(gaps), tuple(jumps))
