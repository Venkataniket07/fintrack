"""The period summary: income, investment and expense by category, what the totals leave out, and
what is pending or not covered by a statement.

Rules: a row belongs to the period by its transaction date. A row in a confirmed
transfer link, or in a category marked exclude_from_spend, is shown as excluded and is in no total. Investment is
its own total, split into money put in (debits) and taken out (credits), and never counts as income or expense.
Other credits are income, other debits expense; a refund is a credit in the refund category, so it is an income
line of its own and is not netted against spend. A row with no category is an "Untagged" line on its side. A row whose
category key is not in the categories in force (renamed or removed in categories.yaml, or the file did not load) is
in no total: it is listed apart as an unknown category, so it is not guessed to be spend or income.
Every row of the period is in exactly one line.
"""

import calendar
from dataclasses import dataclass, replace
from datetime import date

from app import coverage
from app.categorize import Categories
from app.repo import accounts, reports
from app.repo.db import Connection
from app.repo.reports import Pending, PayeeGroup, RowGroup
from app.services import active_rules, history

UNCATEGORISED = "Untagged"
CONFIRMED_TRANSFERS = "Confirmed transfers"
_STATEMENT_KINDS = ("savings", "current", "credit_card")  # a deposit or cash account has no statement to miss


class ReportError(Exception):
    """The message is shown to the user; `code` lets the UI react."""
    code = "bad_range"


class BadRange(ReportError):
    code = "bad_range"


class RangeTooLong(ReportError):
    code = "range_too_long"


class NoAccount(ReportError):
    code = "no_account"


def _known(conn: Connection, account_id: int | None) -> None:
    if account_id is not None and all(a.id != account_id for a in accounts.list_accounts(conn)):
        raise NoAccount("That account is not there.")


@dataclass(frozen=True)
class Line:
    key: str | None  # category key; None for the uncategorised line
    label: str
    count: int
    amount_paise: int
    pending_count: int = 0  # of these rows, the legs of a suggested transfer that still waits for a decision
    pending_paise: int = 0


@dataclass(frozen=True)
class PayeeLine:
    party_id: int | None  # None: rows with no payee
    name: str | None
    count: int
    amount_paise: int


@dataclass(frozen=True)
class Group:
    total_paise: int
    count: int
    lines: tuple[Line, ...]  # largest first, uncategorised last
    payees: tuple[PayeeLine, ...] = ()  # money put in only: the same rows by payee, largest first, none last


@dataclass(frozen=True)
class Investment:
    invested: Group  # debits
    redeemed: Group  # credits


@dataclass(frozen=True)
class ExcludedLine:
    reason: str  # confirmed_transfer | category | unknown_category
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
class MonthAccount:
    account_id: int
    name: str
    spend_paise: int
    income_paise: int
    invested_paise: int  # money put in


@dataclass(frozen=True)
class Month:
    month: str  # YYYY-MM
    date_from: str  # the days of the month the range holds
    date_to: str
    spend_paise: int
    spend_count: int
    income_paise: int
    income_count: int
    invested_paise: int  # money put in
    invested_count: int
    accounts: tuple[MonthAccount, ...]  # the same figures by account, those with none left out
    days: int  # the days of the month the range holds
    covered_days: int  # of them, those every statement account has a statement for
    coverage: str  # full | partial | none: none means no account has a statement for any of the days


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
    unknown_category: tuple[ExcludedLine, ...] = ()  # rows whose key is not in the categories; in no total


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


def _payees(groups: list[PayeeGroup]) -> tuple[PayeeLine, ...]:
    lines = [PayeeLine(g.party_id, g.name, g.count, g.amount_paise) for g in groups]
    return tuple(sorted(lines, key=lambda ln: (ln.party_id is None, -ln.amount_paise, ln.name or "")))


def _side(g: RowGroup, cats: Categories) -> str:
    """Which total a group of rows is in: left_out, unknown, invested, redeemed, expense or income."""
    cat = None if g.category_key is None else cats.get(g.category_key)
    if g.confirmed_link or (cat is not None and cat.exclude_from_spend):
        return "left_out"
    if g.category_key is not None and cat is None:
        return "unknown"
    if cat is not None and cat.kind == "investment":
        return "invested" if g.direction == "debit" else "redeemed"
    return "expense" if g.direction == "debit" else "income"


def _lines(totals: dict[str | None, list[int]], cats: Categories) -> tuple[Line, ...]:
    out: list[Line] = []
    for key, (count, amount, waiting, waiting_paise) in totals.items():
        cat = None if key is None else cats.get(key)
        label = UNCATEGORISED if key is None else (key if cat is None else cat.label)
        out.append(Line(key, label, count, amount, waiting, waiting_paise))
    return tuple(sorted(out, key=lambda ln: (ln.key is None, -ln.amount_paise, ln.label)))


def _group(totals: dict[str | None, list[int]], cats: Categories) -> Group:
    return Group(sum(v[1] for v in totals.values()), sum(v[0] for v in totals.values()), _lines(totals, cats))


def _add(totals: dict[str | None, list[int]], g: RowGroup) -> None:
    t = totals.setdefault(g.category_key, [0, 0, 0, 0])  # count, amount, then the part that waits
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


def _unknown(groups: list[RowGroup]) -> tuple[ExcludedLine, ...]:
    by_key: dict[str, list[int]] = {}  # key -> count, debit, credit
    for g in groups:
        assert g.category_key is not None
        t = by_key.setdefault(g.category_key, [0, 0, 0])
        t[0] += g.count
        t[1 if g.direction == "debit" else 2] += g.amount_paise
    lines = [ExcludedLine("unknown_category", k, k, count, debit, credit) for k, (count, debit, credit) in by_key.items()]
    return tuple(sorted(lines, key=lambda ln: (-(ln.debit_paise + ln.credit_paise), ln.label)))


def _statement_accounts(conn: Connection, account_id: int | None) -> list[tuple[int, str, tuple[coverage.Range, ...]]]:
    """The accounts a statement can be missing for (one when narrowed), each with the ranges its statements cover."""
    covered = {c.account_id: c for c in history.account_coverage(conn)}
    return [(a.id, a.name, () if a.id not in covered else covered[a.id].ranges)
            for a in accounts.list_accounts(conn)
            if a.kind in _STATEMENT_KINDS and (account_id is None or a.id == account_id)]


def _coverage(conn: Connection, date_from: str, date_to: str, account_id: int | None) -> tuple[AccountGap, ...]:
    return tuple(AccountGap(i, name, max((r.period_to for r in ranges), default=None),
                            coverage.uncovered(ranges, date_from, date_to))
                 for i, name, ranges in _statement_accounts(conn, account_id))


def _month_coverage(scope: list[tuple[int, str, tuple[coverage.Range, ...]]], first: date,
                    last: date) -> tuple[int, int, str]:
    """(days, covered days, full | partial | none) of a stretch of days. A day is covered when every account in
    scope has a statement for it, so one account's missing statement makes the month partial however complete the
    others are; none is when no account has a statement for any of the days (or there is no account)."""
    days = (last - first).days + 1
    gaps: list[tuple[int, int]] = []  # the days (as ordinals) some account has no statement for
    any_covered = False
    for _, _, ranges in scope:
        gone = 0
        for r in coverage.uncovered(ranges, first.isoformat(), last.isoformat()):
            start, end = date.fromisoformat(r.period_from).toordinal(), date.fromisoformat(r.period_to).toordinal()
            gaps.append((start, end))
            gone += end - start + 1
        any_covered = any_covered or gone < days
    if not any_covered:
        return days, 0, "none"
    lacking, edge = 0, first.toordinal() - 1  # the union of the gaps, counted once; `edge` is the last day counted
    for start, end in sorted(gaps):
        start = max(start, edge + 1)
        if end >= start:
            lacking += end - start + 1
            edge = end
    return days, days - lacking, "full" if lacking == 0 else "partial"


def summary(conn: Connection, date_from: date | None = None, date_to: date | None = None,
            account_id: int | None = None) -> Summary:
    """The period's totals; with `account_id`, of that account's rows only."""
    start, end = resolve_period(date_from, date_to, today())
    _known(conn, account_id)
    first, last = start.isoformat(), end.isoformat()
    cats = active_rules.categories(conn)
    groups = reports.row_groups(conn, first, last, account_id)

    income: dict[str | None, list[int]] = {}
    expense: dict[str | None, list[int]] = {}
    invested: dict[str | None, list[int]] = {}
    redeemed: dict[str | None, list[int]] = {}
    left_out: list[RowGroup] = []
    unknown: list[RowGroup] = []
    for g in groups:
        side = _side(g, cats)
        if side == "left_out":
            left_out.append(g)
        elif side == "unknown":
            unknown.append(g)
        else:
            _add({"invested": invested, "redeemed": redeemed, "expense": expense, "income": income}[side], g)

    # The rows of a suggested transfer are already in the lines above; they are counted again as the part of their
    # line that waits, so the totals do not change.
    sides = {"invested": invested, "redeemed": redeemed, "expense": expense, "income": income}
    for g in reports.suggested_row_groups(conn, first, last, account_id):
        side = _side(g, cats)
        if side not in ("left_out", "unknown"):
            t = sides[side].setdefault(g.category_key, [0, 0, 0, 0])
            t[2] += g.count
            t[3] += g.amount_paise

    keys = [c.key for c in cats.items if c.kind == "investment" and not c.exclude_from_spend]
    put_in = replace(_group(invested, cats), payees=_payees(reports.payee_groups(conn, first, last, keys, account_id)))

    return Summary(first, last, reports.has_active_imports(conn), _group(income, cats), _group(expense, cats),
                   Investment(put_in, _group(redeemed, cats)), _excluded(left_out, cats),
                   reports.pending_links(conn, first, last, account_id), _coverage(conn, first, last, account_id),
                   _unknown(unknown))


_MAX_MONTHS = 24


def _month_span(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + end.month - start.month + 1


def monthly(conn: Connection, date_from: date, date_to: date, account_id: int | None = None) -> tuple[Month, ...]:
    """Spends, income and money put in for each calendar month from `date_from` to `date_to`, a month the range
    cuts short counting only its days in the range. The rules are the summary's: a month's totals are what the
    summary of the same days gives. Each month also says how much of it the imported statements cover, so a month
    with no statement is not read as a month with no spending."""
    if date_from > date_to:
        raise BadRange("The start date is after the end date.")
    if _month_span(date_from, date_to) > _MAX_MONTHS:
        raise RangeTooLong("Choose up to two years.")
    _known(conn, account_id)
    cats = active_rules.categories(conn)
    scope = _statement_accounts(conn, account_id)
    sums: dict[str, dict[str, list[int]]] = {}
    by_account: dict[str, dict[int, dict[str, int]]] = {}  # month, account, side: paise
    names: dict[int, str] = {}
    for g in reports.month_groups(conn, date_from.isoformat(), date_to.isoformat(), account_id):
        side = _side(g, cats)
        if side in ("expense", "income", "invested"):
            t = sums.setdefault(g.month, {}).setdefault(side, [0, 0])
            t[0] += g.count
            t[1] += g.amount_paise
            names[g.account_id] = g.account_name
            a = by_account.setdefault(g.month, {}).setdefault(g.account_id, {})
            a[side] = a.get(side, 0) + g.amount_paise
    out: list[Month] = []
    y, m = date_from.year, date_from.month
    for _ in range(_month_span(date_from, date_to)):
        first = max(date(y, m, 1), date_from)
        last = min(date(y, m, calendar.monthrange(y, m)[1]), date_to)
        got = sums.get(f"{y:04d}-{m:02d}", {})
        sp, inc, inv = (got.get(k, [0, 0]) for k in ("expense", "income", "invested"))
        accounts = tuple(
            MonthAccount(i, names[i], a.get("expense", 0), a.get("income", 0), a.get("invested", 0))
            for i, a in sorted(by_account.get(f"{y:04d}-{m:02d}", {}).items()))
        out.append(Month(f"{y:04d}-{m:02d}", first.isoformat(), last.isoformat(), sp[1], sp[0], inc[1], inc[0],
                         inv[1], inv[0], accounts, *_month_coverage(scope, first, last)))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return tuple(out)
