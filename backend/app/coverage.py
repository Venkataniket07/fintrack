"""Which dates an account's statements cover, and where they do not. Pure: dates are ISO text, money is
integer paise, and nothing here reads the database.

Statements are laid on a calendar. Ones that meet or overlap make one range; dates between two ranges are
a gap. Where two statements meet, the closing balance of the one should be the opening balance of the
next: if not, something is missing or was entered twice (a jump). Across a gap the same comparison tells
whether anything moved: equal balances mean the dates held no transactions, so they are not a gap and the
two statements stay one range. (A statement whose period was taken from its first and last row would
otherwise show its quiet edge days as a gap.) A gap that is reported has differing or unknown balances.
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
    balances_match: bool | None  # False: something is missing across the gap; None: a balance is unknown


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
            match = None if tail.closing_paise is None or s.opening_paise is None else tail.closing_paise == s.opening_paise
            if match is not True:  # equal balances: the dates between held nothing, so the range goes on
                ranges.append(Range(start, tail.period_to))
                first_missing, last_missing = after, _day(s.period_from) - timedelta(days=1)
                gaps.append(Gap(first_missing.isoformat(), last_missing.isoformat(),
                                (last_missing - first_missing).days + 1, tail.closing_paise, s.opening_paise, match))
                start = s.period_from
        elif (_day(s.period_from) == after and tail.closing_paise is not None and s.opening_paise is not None
              and tail.closing_paise != s.opening_paise):
            jumps.append(Jump(tail.import_id, s.import_id, tail.period_to, s.period_from, tail.closing_paise,
                              s.opening_paise))
        if s.period_to > tail.period_to:
            tail = s
    ranges.append(Range(start, tail.period_to))
    return Coverage(tuple(ranges), tuple(gaps), tuple(jumps))


def uncovered(ranges: tuple[Range, ...], start: str, end: str) -> tuple[Range, ...]:
    """The dates from `start` to `end` (both included) that no range covers, oldest first. `ranges` are
    those of `build`: ordered and apart, so one pass is enough."""
    out: list[Range] = []
    cursor = _day(start)
    last = _day(end)
    for r in ranges:
        if cursor > last:
            break
        r_from, r_to = _day(r.period_from), _day(r.period_to)
        if r_to < cursor:
            continue
        if r_from > cursor:
            out.append(Range(cursor.isoformat(), min(r_from - timedelta(days=1), last).isoformat()))
        cursor = max(cursor, r_to + timedelta(days=1))
    if cursor <= last:
        out.append(Range(cursor.isoformat(), last.isoformat()))
    return tuple(out)
