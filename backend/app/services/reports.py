"""The period summary (task 9.1): income, investment and expense by category, what the totals leave out, and
what is pending or not covered by a statement.

Rules (plan/decisions.md "Dashboard"): a row belongs to the period by its transaction date. A row in a confirmed
transfer link, or in a category marked exclude_from_spend, is shown as excluded and is in no total. Investment is
its own total, split into money put in (debits) and taken out (credits), and never counts as income or expense.
Other credits are income, other debits expense; a refund is a credit in the refund category, so it is an income
line of its own and is not netted against spend. A row with no category is an "Uncategorised" line on its side.
Every row of the period is in exactly one line.
"""

from dataclasses import dataclass
from datetime import date

from app import coverage
from app.categorize import Categories, active_categories
from app.repo import accounts, reports
from app.repo.db import Connection
from app.repo.reports import Pending, RowGroup
from app.services import history

UNCATEGORISED = "Uncategorised"
CONFIRMED_TRANSFERS = "Confirmed transfers"
_STATEMENT_KINDS = ("savings", "current", "credit_card")  # a deposit or cash account has no statement to miss


class ReportError(Exception):
    """The message is shown to the user; `code` lets the UI react."""
    code = "bad_range"


class BadRange(ReportError):
    code = "bad_range"


class RangeTooLong(ReportError):
    code = "range_too_long"


@dataclass(frozen=True)
class Line:
    key: str | None  # category key; None for the uncategorised line
    label: str
    count: int
    amount_paise: int


@dataclass(frozen=True)
class Group:
    total_paise: int
    count: int
    lines: tuple[Line, ...]  # largest first, uncategorised last


@dataclass(frozen=True)
class Investment:
    invested: Group  # debits
    redeemed: Group  # credits


@dataclass(frozen=True)
class ExcludedLine:
    reason: str  # confirmed_transfer | category
    key: str | None
    label: str
    count: int
    debit_paise: int
    credit_paise: int


@dataclass(frozen=True)
class Excluded:
    count: int
    debit_paise: int  # debits and credits are not netted
    credit_paise: int
    lines: tuple[ExcludedLine, ...]


@dataclass(frozen=True)
class AccountGap:
    account_id: int
    account_name: str
    last_covered: str | None  # the last date any active statement of the account reaches
    missing: tuple[coverage.Range, ...]  # dates of the period no statement covers


@dataclass(frozen=True)
class Summary:
    date_from: str
    date_to: str
    has_imports: bool
    income: Group
    expense: Group
    investment: Investment
    excluded: Excluded
    pending: Pending
    coverage: tuple[AccountGap, ...]


def today() -> date:
    return date.today()


def _one_year_later(start: date) -> date:
    try:
        return start.replace(year=start.year + 1)
    except ValueError:  # 29 February: the month's last day, as for a fixed-day payment
        return date(start.year + 1, 2, 28)


def resolve_period(date_from: date | None, date_to: date | None, now: date) -> tuple[date, date]:
    """The period asked for, or this month from its 1st to `now`. It may be a year long at most: the end must be
    before the start's date one year later."""
    if date_from is None and date_to is None:
        return now.replace(day=1), now
    if date_from is None or date_to is None:
        raise BadRange("Give both dates, or neither for this month so far.")
    if date_from > date_to:
        raise BadRange("The start date is after the end date.")
    if date_to >= _one_year_later(date_from):
        raise RangeTooLong("Choose up to one year.")
    return date_from, date_to


def _lines(totals: dict[str | None, list[int]], cats: Categories) -> tuple[Line, ...]:
    out: list[Line] = []
    for key, (count, amount) in totals.items():
        cat = None if key is None else cats.get(key)
        out.append(Line(key, UNCATEGORISED if key is None else (key if cat is None else cat.label), count, amount))
    return tuple(sorted(out, key=lambda ln: (ln.key is None, -ln.amount_paise, ln.label)))


def _group(totals: dict[str | None, list[int]], cats: Categories) -> Group:
    return Group(sum(v[1] for v in totals.values()), sum(v[0] for v in totals.values()), _lines(totals, cats))


def _add(totals: dict[str | None, list[int]], g: RowGroup) -> None:
    t = totals.setdefault(g.category_key, [0, 0])
    t[0] += g.count
    t[1] += g.amount_paise


def _excluded(groups: list[RowGroup], cats: Categories) -> Excluded:
    by_key: dict[str | None, list[int]] = {}  # key -> count, debit, credit; None: confirmed transfers
    for g in groups:
        k = None if g.confirmed_link else g.category_key
        t = by_key.setdefault(k, [0, 0, 0])
        t[0] += g.count
        t[1 if g.direction == "debit" else 2] += g.amount_paise
    lines: list[ExcludedLine] = []
    for k, (count, debit, credit) in by_key.items():
        if k is None:
            lines.append(ExcludedLine("confirmed_transfer", None, CONFIRMED_TRANSFERS, count, debit, credit))
        else:
            cat = cats.get(k)
            lines.append(ExcludedLine("category", k, k if cat is None else cat.label, count, debit, credit))
    lines.sort(key=lambda ln: (ln.reason != "confirmed_transfer", -(ln.debit_paise + ln.credit_paise), ln.label))
    return Excluded(sum(ln.count for ln in lines), sum(ln.debit_paise for ln in lines),
                    sum(ln.credit_paise for ln in lines), tuple(lines))


def _coverage(conn: Connection, date_from: str, date_to: str) -> tuple[AccountGap, ...]:
    covered = {c.account_id: c for c in history.account_coverage(conn)}
    out: list[AccountGap] = []
    for a in accounts.list_accounts(conn):
        if a.kind not in _STATEMENT_KINDS:
            continue
        c = covered.get(a.id)
        ranges = () if c is None else c.ranges
        out.append(AccountGap(a.id, a.name, max((r.period_to for r in ranges), default=None),
                              coverage.uncovered(ranges, date_from, date_to)))
    return tuple(out)


def summary(conn: Connection, date_from: date | None = None, date_to: date | None = None) -> Summary:
    start, end = resolve_period(date_from, date_to, today())
    first, last = start.isoformat(), end.isoformat()
    cats = active_categories()
    groups = reports.row_groups(conn, first, last)

    income: dict[str | None, list[int]] = {}
    expense: dict[str | None, list[int]] = {}
    invested: dict[str | None, list[int]] = {}
    redeemed: dict[str | None, list[int]] = {}
    left_out: list[RowGroup] = []
    for g in groups:
        cat = None if g.category_key is None else cats.get(g.category_key)
        if g.confirmed_link or (cat is not None and cat.exclude_from_spend):
            left_out.append(g)
        elif cat is not None and cat.kind == "investment":
            _add(invested if g.direction == "debit" else redeemed, g)
        else:
            _add(expense if g.direction == "debit" else income, g)

    return Summary(first, last, reports.has_active_imports(conn), _group(income, cats), _group(expense, cats),
                   Investment(_group(invested, cats), _group(redeemed, cats)), _excluded(left_out, cats),
                   reports.pending_links(conn, first, last), _coverage(conn, first, last))
