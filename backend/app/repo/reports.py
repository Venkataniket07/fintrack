"""Read-only sums behind the reports: rows of a period grouped by category, side and link state."""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class RowGroup:
    category_key: str | None  # None: no category
    direction: str  # debit | credit
    confirmed_link: bool  # the row is a leg of a confirmed transfer link
    count: int
    amount_paise: int


@dataclass(frozen=True)
class MonthGroup(RowGroup):
    month: str  # YYYY-MM of the row's date
    account_id: int
    account_name: str


@dataclass(frozen=True)
class PayeeGroup:
    party_id: int | None  # None: the row has no payee
    name: str | None
    count: int
    amount_paise: int


@dataclass(frozen=True)
class Pending:
    count: int
    amount_paise: int


def _only(account_id: int | None, column: str = "t.account_id") -> tuple[str, tuple[int, ...]]:
    """The SQL and its parameter that keep one account's rows; nothing when no account is asked for."""
    return ("", ()) if account_id is None else (f" AND {column} = ?", (account_id,))


def row_groups(conn: sqlite3.Connection, date_from: str, date_to: str,
               account_id: int | None = None) -> list[RowGroup]:
    """Every row dated from `date_from` to `date_to` (both included) is in exactly one group; with `account_id`,
    only that account's rows are."""
    only, args = _only(account_id)
    rows = conn.execute(
        "SELECT category_key, direction, linked, COUNT(*), SUM(amount_paise) FROM ("
        " SELECT t.category_key, t.direction, t.amount_paise,"
        "  CASE WHEN EXISTS (SELECT 1 FROM transfer_link l WHERE l.status = 'confirmed' AND l.debit_txn_id = t.id)"
        "         OR EXISTS (SELECT 1 FROM transfer_link l WHERE l.status = 'confirmed' AND l.credit_txn_id = t.id)"
        "       THEN 1 ELSE 0 END AS linked"
        f' FROM "transaction" t WHERE t.txn_date BETWEEN ? AND ?{only}) AS period_rows'
        " GROUP BY category_key, direction, linked", (date_from, date_to, *args))
    return [RowGroup(r[0], r[1], bool(r[2]), r[3], r[4]) for r in rows]


def suggested_row_groups(conn: sqlite3.Connection, date_from: str, date_to: str,
                         account_id: int | None = None) -> list[RowGroup]:
    """The rows of the period that are a leg of a suggested transfer link and of no confirmed one, grouped as
    `row_groups` does: the part of each group that still waits for a decision."""
    only, args = _only(account_id)
    rows = conn.execute(
        "SELECT t.category_key, t.direction, COUNT(*), SUM(t.amount_paise)"
        f' FROM "transaction" t WHERE t.txn_date BETWEEN ? AND ?{only}'
        " AND (EXISTS (SELECT 1 FROM transfer_link l WHERE l.status = 'suggested' AND l.debit_txn_id = t.id)"
        "   OR EXISTS (SELECT 1 FROM transfer_link l WHERE l.status = 'suggested' AND l.credit_txn_id = t.id))"
        " AND NOT (EXISTS (SELECT 1 FROM transfer_link l WHERE l.status = 'confirmed' AND l.debit_txn_id = t.id)"
        "   OR EXISTS (SELECT 1 FROM transfer_link l WHERE l.status = 'confirmed' AND l.credit_txn_id = t.id))"
        " GROUP BY t.category_key, t.direction", (date_from, date_to, *args))
    return [RowGroup(r[0], r[1], False, r[2], r[3]) for r in rows]


_LINKED = (
    "CASE WHEN EXISTS (SELECT 1 FROM transfer_link l WHERE l.status = 'confirmed' AND l.debit_txn_id = t.id)"
    "       OR EXISTS (SELECT 1 FROM transfer_link l WHERE l.status = 'confirmed' AND l.credit_txn_id = t.id)"
    "     THEN 1 ELSE 0 END"
)


def month_groups(conn: sqlite3.Connection, date_from: str, date_to: str,
                 account_id: int | None = None) -> list[MonthGroup]:
    """The same groups as `row_groups`, one set for each calendar month the rows are dated in and each account."""
    only, args = _only(account_id)
    rows = conn.execute(
        "SELECT category_key, direction, linked, COUNT(*), SUM(amount_paise), month, account_id, account_name FROM ("
        f" SELECT t.category_key, t.direction, t.amount_paise, substr(t.txn_date, 1, 7) AS month, {_LINKED} AS linked,"
        "  t.account_id AS account_id, a.name AS account_name"
        f' FROM "transaction" t JOIN account a ON a.id = t.account_id WHERE t.txn_date BETWEEN ? AND ?{only})'
        " AS period_rows GROUP BY month, account_id, category_key, direction, linked", (date_from, date_to, *args))
    return [MonthGroup(r[0], r[1], bool(r[2]), r[3], r[4], r[5], r[6], r[7]) for r in rows]


def payee_groups(conn: sqlite3.Connection, date_from: str, date_to: str,
                 category_keys: Sequence[str], account_id: int | None = None) -> list[PayeeGroup]:
    """Debits in these categories by payee, leaving out the legs of a confirmed transfer link."""
    if not category_keys:
        return []
    marks = ", ".join("?" for _ in category_keys)
    only, args = _only(account_id)
    rows = conn.execute(
        "SELECT t.party_id, p.name, COUNT(*), SUM(t.amount_paise)"
        ' FROM "transaction" t LEFT JOIN party p ON p.id = t.party_id'
        f" WHERE t.txn_date BETWEEN ? AND ? AND t.direction = 'debit' AND t.category_key IN ({marks})"
        f"{only} AND {_LINKED} = 0 GROUP BY t.party_id", (date_from, date_to, *category_keys, *args))
    return [PayeeGroup(r[0], r[1], r[2], r[3]) for r in rows]


def pending_links(conn: sqlite3.Connection, date_from: str, date_to: str, account_id: int | None = None) -> Pending:
    """Suggested links with a statement row in the period: not yet applied to the totals. With `account_id`, the
    row in the period is the account's."""
    only, args = _only(account_id)
    count, amount = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(l.amount_paise), 0) FROM transfer_link l WHERE l.status = 'suggested' AND ("
        f' EXISTS (SELECT 1 FROM "transaction" t WHERE t.id = l.debit_txn_id AND t.txn_date BETWEEN ? AND ?{only})'
        f' OR EXISTS (SELECT 1 FROM "transaction" t WHERE t.id = l.credit_txn_id AND t.txn_date BETWEEN ? AND ?{only}))',
        (date_from, date_to, *args, date_from, date_to, *args)).fetchone()
    return Pending(count, amount)


def has_active_imports(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT EXISTS (SELECT 1 FROM \"import\" WHERE status = 'active')").fetchone()[0] == 1
