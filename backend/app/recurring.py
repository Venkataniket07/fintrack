"""Recurring-series detection: which rows are one payment or receipt that repeats.

Pure functions, no database. Rows of one account, party and direction with exactly the same amount form a
candidate, the same key the schema keeps a series under. It is a series when its months line up on a cadence:
weekly by 6 to 8 days between rows, the others by whole calendar periods (1, 3, 6 or 12 months) so rent that
moves around inside its month still counts as monthly. A period may be missed now and then, not often. A
payment, debit or credit, that falls on the same day of the month (the month's last day when it is shorter)
has a `due_day`. A weekend or bank holiday moves a payment to a later working day, so a row up to 3 days
after the due day still fits, if most rows are on the day itself. Rent and insurance, whose day varies, have
none, and neither does a weekly series. The detector only suggests; the user confirms.
"""

from calendar import monthrange
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from app import coverage

MIN_ROWS = 3
MIN_ROWS_YEARLY = 2  # a yearly premium is seen once a year
MIN_ROWS_WEEKLY = 4
MAX_PER_PERIOD = 2  # two same-amount payments to one payee in a period are accepted as one series
MIN_COVERAGE = 0.75  # share of the periods between the first and last row that hold a row
WEEK_GAP = range(6, 9)  # days between weekly rows
GRACE_DAYS = 5  # a payment this long after its due date is late, not missed
SHIFT_DAYS = 3  # a weekend or bank holiday moves a payment up to this many days later, never earlier
_STEPS = ((12, "yearly"), (6, "half_yearly"), (3, "quarterly"), (1, "monthly"))  # months; longest first
_MONTHS = {name: step for step, name in _STEPS}


@dataclass(frozen=True)
class Row:
    id: int
    account_id: int
    party_id: int
    direction: str  # debit | credit
    txn_date: str  # ISO
    amount_paise: int


@dataclass(frozen=True)
class Series:
    account_id: int
    party_id: int
    direction: str
    cadence: str  # weekly | monthly | quarterly | half_yearly | yearly
    due_day: int | None  # 1..31 for a fixed-day debit (29..31 mean the month's last day when shorter), else None
    expected_amount_paise: int
    txn_ids: tuple[int, ...]  # the occurrences, in date order
    first_date: str
    last_date: str

    @property
    def key(self) -> tuple[int, int, str, str, int]:
        """What the schema keeps one series under."""
        return self.account_id, self.party_id, self.direction, self.cadence, self.expected_amount_paise


@dataclass(frozen=True)
class Timing:
    next_due: str  # ISO: the first expected date that is not yet missed
    missed: int  # expected dates since the last payment that have passed, grace included


def _real(r: Row) -> date | None:
    """The row's date; None for text that is not a real date (the schema only checks its shape)."""
    try:
        return date.fromisoformat(r.txn_date)
    except ValueError:
        return None


def _month_index(d: date) -> int:
    return d.year * 12 + d.month - 1


def _weekly(days: list[date]) -> bool:
    gaps = [(b - a).days for a, b in zip(days, days[1:])]
    return len(days) >= MIN_ROWS_WEEKLY and all(g in WEEK_GAP for g in gaps)


def _cadence(days: list[date]) -> str | None:
    """The longest cadence the rows keep to, or None."""
    if _weekly(days):
        return "weekly"
    per_period: dict[int, int] = defaultdict(int)
    for d in days:
        per_period[_month_index(d)] += 1
    if max(per_period.values()) > MAX_PER_PERIOD:
        return None
    periods = sorted(per_period)
    for step, name in _STEPS:
        needed = MIN_ROWS_YEARLY if step == 12 else MIN_ROWS
        if len(periods) < needed or any((b - a) % step for a, b in zip(periods, periods[1:])):
            continue
        slots = (periods[-1] - periods[0]) // step + 1
        if len(periods) / slots >= MIN_COVERAGE:
            return name
    return None


def _due_date(year: int, month: int, day: int) -> date:
    """The due day in a month: the month's last day when it is shorter."""
    return date(year, month, min(day, monthrange(year, month)[1]))


def _late_by(d: date, day: int) -> int | None:
    """How many days after the due day `d` fell, or None if it does not fit that day. A payment lands on the
    due day or up to SHIFT_DAYS after it, on a working day; a due day at the month's end may land in the next
    month, so the month before is tried too."""
    year, month = divmod(_month_index(d) - 1, 12)
    for y, m in ((d.year, d.month), (year, month + 1)):
        late = (d - _due_date(y, m, day)).days
        if 0 <= late <= SHIFT_DAYS and (late == 0 or d.weekday() < 5):
            return late
    return None


def _due_day(days: list[date]) -> int | None:
    """The day of month the rows are due on: every row falls on it or a few days after, and most fall on it. The
    day most rows are on wins, the later one on a tie. None when the day varies."""
    best: tuple[int, int] | None = None  # (rows on the day itself, day)
    for day in range(1, 32):
        exact = 0
        for d in days:
            late = _late_by(d, day)
            if late is None:
                break
            exact += late == 0
        else:
            if exact * 2 > len(days) and (best is None or exact >= best[0]):
                best = exact, day
    return best[1] if best else None


def _period(last: date, due_day: int | None) -> int:
    """The month index `last` was paid for: a month-end payment that moved into the next month's first days
    belongs to the month before."""
    index = _month_index(last)
    return index - 1 if due_day is not None and due_day >= 29 and last.day <= SHIFT_DAYS else index


def _expected(last: date, cadence: str, due_day: int | None, n: int) -> tuple[date, date]:
    """The n-th expected date after `last`, and the latest it may fall on: that date, or the end of its month
    when the day varies. Counted from `last`, so a clamped month does not pull later ones down."""
    if cadence == "weekly":
        due = last + timedelta(days=7 * n)
        return due, due
    year, month = divmod(_period(last, due_day) + _MONTHS[cadence] * n, 12)
    end = monthrange(year, month + 1)[1]
    due = date(year, month + 1, min(due_day or last.day, end))
    return due, due if due_day else date(year, month + 1, end)


def _beyond_horizon(last: date, today: date) -> bool:
    """A last payment more than a year ahead is a misread date: the calendar arithmetic below would run off the end
    of year 9999."""
    return last.year > today.year + 1


def timing(last_date: str, cadence: str, due_day: int | None, today: date) -> Timing | None:
    """When the series is next due, given its last payment, and how many payments since then were missed.
    None when `last_date` is not a real date."""
    try:
        last = date.fromisoformat(last_date)
    except ValueError:
        return None
    if _beyond_horizon(last, today):
        return None
    missed = 0
    while True:
        due, latest = _expected(last, cadence, due_day, missed + 1)
        if today <= latest + timedelta(days=GRACE_DAYS):
            return Timing(due.isoformat(), missed)
        missed += 1


def _window(due: date, latest: date) -> tuple[date, date]:
    """The first and last day an expected payment could fall on, grace included: a fixed day gives its due date
    onward, a day that varies gives the whole month."""
    return (due if latest == due else due.replace(day=1)), latest + timedelta(days=GRACE_DAYS)


def missed_windows(last_date: str, cadence: str, due_day: int | None, today: date) -> list[tuple[date, date]]:
    """For each payment `timing` counts as missed, the first and last day it could have fallen on (see `_window`).
    Empty when nothing is missed or `last_date` is not a real date."""
    try:
        last = date.fromisoformat(last_date)
    except ValueError:
        return []
    if _beyond_horizon(last, today):
        return []
    out: list[tuple[date, date]] = []
    while True:
        window = _window(*_expected(last, cadence, due_day, len(out) + 1))
        if today <= window[1]:
            return out
        out.append(window)


State = Literal["paid", "due", "missed", "no_statement", "upcoming"]
PAID: State = "paid"
DUE: State = "due"
MISSED: State = "missed"
NO_STATEMENT: State = "no_statement"
UPCOMING: State = "upcoming"


@dataclass(frozen=True)
class Occurrence:
    date: str  # ISO: the last payment, or the day an expected payment is due
    state: State


def occurrences(last_date: str, cadence: str, due_day: int | None, today: date,
                ranges: tuple[coverage.Range, ...]) -> list[Occurrence]:
    """The last payment (paid), then each expected payment after it up to the first one still to come, which is due
    from its first possible day and upcoming before. One that is past its grace days is missed only when a statement
    covers every day it could have fallen on: otherwise the statements cannot say, so it is no statement. `ranges` are
    the account's covered dates (`coverage.build`). Empty when `last_date` is not a real date."""
    try:
        last = date.fromisoformat(last_date)
    except ValueError:
        return []
    if _beyond_horizon(last, today):
        return []
    out = [Occurrence(last_date, PAID)]
    while True:
        due, latest = _expected(last, cadence, due_day, len(out))
        start, end = _window(due, latest)
        if today <= end:
            out.append(Occurrence(due.isoformat(), DUE if today >= start else UPCOMING))
            return out
        unseen = coverage.uncovered(ranges, start.isoformat(), end.isoformat())
        out.append(Occurrence(due.isoformat(), NO_STATEMENT if unseen else MISSED))


@dataclass(frozen=True)
class AmountGroup:
    """Payments to one payee that repeat on a cadence with an amount that changes, and that no series holds."""
    account_id: int
    party_id: int
    direction: str
    cadence: str
    txn_ids: tuple[int, ...]  # in date order


def changing_amount_groups(rows: list[Row]) -> list[AmountGroup]:
    """Groups by account, payee and direction whose amounts, within 20% of the median, repeat on a cadence
    with at least two different amounts. Rows farther from the median are left out. The caller removes rows
    that are already in a series."""
    groups: dict[tuple[int, int, str], list[tuple[date, Row]]] = defaultdict(list)
    for r in rows:
        if (d := _real(r)) is not None:
            groups[(r.account_id, r.party_id, r.direction)].append((d, r))
    found: list[AmountGroup] = []
    for (account, party, direction), dated in groups.items():
        median = sorted(r.amount_paise for _, r in dated)[(len(dated) - 1) // 2]
        near = sorted((p for p in dated if abs(p[1].amount_paise - median) * 5 <= median), key=lambda p: (p[0], p[1].id))
        if len(near) < MIN_ROWS or len({r.amount_paise for _, r in near}) < 2:
            continue
        if (cadence := _cadence([d for d, _ in near])) is not None:
            found.append(AmountGroup(account, party, direction, cadence, tuple(r.id for _, r in near)))
    found.sort(key=lambda g: (g.account_id, g.party_id, g.direction))
    return found


def detect(rows: list[Row]) -> list[Series]:
    """The series the rows form, in a fixed order. A row belongs to at most one: its amount picks the group."""
    groups: dict[tuple[int, int, str, int], list[tuple[date, Row]]] = defaultdict(list)
    for r in rows:
        if (d := _real(r)) is not None:
            groups[(r.account_id, r.party_id, r.direction, r.amount_paise)].append((d, r))
    found: list[Series] = []
    for (account, party, direction, amount), dated in groups.items():
        dated.sort(key=lambda p: (p[0], p[1].id))
        days = [d for d, _ in dated]
        if (cadence := _cadence(days)) is None:
            continue
        due = _due_day(days) if cadence != "weekly" else None
        found.append(Series(account, party, direction, cadence, due, amount, tuple(r.id for _, r in dated),
                            dated[0][1].txn_date, dated[-1][1].txn_date))
    found.sort(key=lambda s: s.key)
    return found


@dataclass(frozen=True)
class Reason:
    points: int
    text: str


_PAYMENT_POINTS, _PAYMENTS_COUNTED = 3, 10  # 30 at most
_REGULAR_POINTS = 25  # all of it when every period it could be seen in holds a payment
_SAME_AMOUNT_POINTS = 25  # a series is always one exact amount
_DAY_POINTS = 20  # a fixed day of the month
_PERIODS = {"monthly": "month", "quarterly": "quarter", "half_yearly": "half year", "yearly": "year"}


def _ordinal(day: int) -> str:
    if 10 <= day % 100 <= 20:
        return f"{day}th"
    return f"{day}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(day % 10, 'th') }"


def score(cadence: str, due_day: int | None, payments: int, first_date: str, last_date: str) -> tuple[int, tuple[Reason, ...]]:
    """How much the series looks like a real recurring payment, 0 to 100, and the reasons the points come from:
    how many payments it has (3 each up to 10), how regularly its periods hold one (up to 25), the same amount every
    time (25), and a fixed day of the month (20). The reasons add up to the score. It judges only the series."""
    reasons = [Reason(_PAYMENT_POINTS * min(payments, _PAYMENTS_COUNTED), f"{payments} payments seen")]
    if cadence == "weekly":
        reasons.append(Reason(_REGULAR_POINTS, "Every week, 6 to 8 days apart"))
    else:
        step = _MONTHS[cadence]
        first, last = date.fromisoformat(first_date), date.fromisoformat(last_date)
        slots = (_month_index(last) - _month_index(first)) // step + 1
        held = min(payments, slots)
        noun = _PERIODS[cadence]
        if held == slots:
            text = "Paid every month it could be seen" if noun == "month" else f"Paid every {noun}"
        else:
            text = f"Paid in {held} of {slots} {noun}s"
        reasons.append(Reason((_REGULAR_POINTS * held + slots // 2) // slots, text))
    reasons.append(Reason(_SAME_AMOUNT_POINTS, "Exactly the same amount every time"))
    if cadence != "weekly":
        if due_day is None:
            reasons.append(Reason(0, "The day of the month changes"))
        else:
            when = "At the end of the month" if due_day >= 29 else f"On or just after the {_ordinal(due_day)}"
            reasons.append(Reason(_DAY_POINTS, f"{when} every time"))
    if payments < MIN_ROWS + 1:
        reasons.append(Reason(0, f"Only {payments} payments so far"))
    return sum(r.points for r in reasons), tuple(reasons)
