"""Read-only sums behind the reports: rows of a period grouped by category, side and link state."""

import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class RowGroup:
    category_key: str | None  # None: no category
    direction: str  # debit | credit
    confirmed_link: bool  # the row is a leg of a confirmed transfer link
    count: int
    amount_paise: int


@dataclass(frozen=True)
class Pending:
    count: int
    amount_paise: int


def row_groups(conn: sqlite3.Connection, date_from: str, date_to: str) -> list[RowGroup]:
    """Every row dated from `date_from` to `date_to` (both included) is in exactly one group."""
    rows = conn.execute(
        "SELECT category_key, direction, linked, COUNT(*), SUM(amount_paise) FROM ("
        " SELECT t.category_key, t.direction, t.amount_paise,"
        "  CASE WHEN EXISTS (SELECT 1 FROM transfer_link l WHERE l.status = 'confirmed' AND l.debit_txn_id = t.id)"
        "         OR EXISTS (SELECT 1 FROM transfer_link l WHERE l.status = 'confirmed' AND l.credit_txn_id = t.id)"
        "       THEN 1 ELSE 0 END AS linked"
        ' FROM "transaction" t WHERE t.txn_date BETWEEN ? AND ?) AS period_rows'
        " GROUP BY category_key, direction, linked", (date_from, date_to))
    return [RowGroup(r[0], r[1], bool(r[2]), r[3], r[4]) for r in rows]


def pending_links(conn: sqlite3.Connection, date_from: str, date_to: str) -> Pending:
    """Suggested links with a statement row in the period: not yet applied to the totals."""
    count, amount = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(l.amount_paise), 0) FROM transfer_link l WHERE l.status = 'suggested' AND ("
        ' EXISTS (SELECT 1 FROM "transaction" t WHERE t.id = l.debit_txn_id AND t.txn_date BETWEEN ? AND ?)'
        ' OR EXISTS (SELECT 1 FROM "transaction" t WHERE t.id = l.credit_txn_id AND t.txn_date BETWEEN ? AND ?))',
        (date_from, date_to, date_from, date_to)).fetchone()
    return Pending(count, amount)


def has_active_imports(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT EXISTS (SELECT 1 FROM \"import\" WHERE status = 'active')").fetchone()[0] == 1
