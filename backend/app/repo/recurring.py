"""Recurring series: the rows a detector may read, writing its suggestions, and reading and deciding series.
Nothing here confirms a series on its own; the caller says which status to set."""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from app.recurring import Row, Series
from app.repo.db import transaction, utc_now

SeriesKey = tuple[int, int, str, str, int]  # account, party, direction, cadence, expected amount

_CONFIRMED_TRANSFER = ("EXISTS (SELECT 1 FROM transfer_link l WHERE l.status = 'confirmed'"
                       " AND (l.debit_txn_id = t.id OR l.credit_txn_id = t.id))")


@dataclass(frozen=True)
class Saved:
    added: int
    kept: int  # already suggested, refreshed in place
    removed: int


@dataclass(frozen=True)
class SeriesRow:
    id: int
    account_id: int
    account_name: str
    party_id: int
    party_name: str
    direction: str
    cadence: str
    due_day: int | None
    expected_amount_paise: int
    status: str  # suggested | confirmed | dismissed
    occurrences: int
    first_date: str | None  # None when no row is left in the series
    last_date: str | None


@dataclass(frozen=True)
class Other:
    """A payment to the same party that is not in the series."""
    txn_date: str
    amount_paise: int


def candidate_rows(conn: sqlite3.Connection) -> list[Row]:
    """Rows with a counterparty that is not the user, and in no confirmed transfer: a confirmed transfer is
    the user's own money moving, not a payment that recurs."""
    rows = conn.execute(
        'SELECT t.id, t.account_id, t.party_id, t.direction, t.txn_date, t.amount_paise FROM "transaction" t'
        " JOIN party p ON p.id = t.party_id WHERE p.kind <> 'self'"
        " AND NOT " + _CONFIRMED_TRANSFER + " ORDER BY t.id")
    return [Row(*r) for r in rows]


def series_txn_ids(conn: sqlite3.Connection) -> set[int]:
    """Rows in any series, suggested, confirmed or dismissed."""
    return {r[0] for r in conn.execute("SELECT transaction_id FROM recurring_series_txn")}


def decided_keys(conn: sqlite3.Connection) -> set[SeriesKey]:
    """Keys of the series the user confirmed or dismissed: a detector leaves them alone."""
    return {(a, p, d, c, e) for a, p, d, c, e in conn.execute(
        "SELECT account_id, party_id, direction, cadence, expected_amount_paise FROM recurring_series"
        " WHERE status <> 'suggested'")}


def decided_txn_ids(conn: sqlite3.Connection) -> set[int]:
    """Rows already in a confirmed or dismissed series."""
    return {r[0] for r in conn.execute(
        "SELECT o.transaction_id FROM recurring_series_txn o JOIN recurring_series s ON s.id = o.series_id"
        " WHERE s.status <> 'suggested'")}


_SERIES = (
    "SELECT s.id, s.account_id, a.name, s.party_id, p.name, s.direction, s.cadence, s.due_day,"
    " s.expected_amount_paise, s.status, COUNT(t.id), MIN(t.txn_date), MAX(t.txn_date)"
    " FROM recurring_series s JOIN account a ON a.id = s.account_id JOIN party p ON p.id = s.party_id"
    ' LEFT JOIN recurring_series_txn o ON o.series_id = s.id LEFT JOIN "transaction" t ON t.id = o.transaction_id')
_SERIES_GROUP = (" GROUP BY s.id, a.name, p.name ORDER BY CASE s.status WHEN 'suggested' THEN 0"
                 " WHEN 'confirmed' THEN 1 ELSE 2 END, p.name, s.id")


# A series a merge folded into another is kept for the merge's Undo and is not a series any more.
_LIVE = " WHERE s.dropped_into_id IS NULL"


def list_series(conn: sqlite3.Connection, status: str | None = None) -> list[SeriesRow]:
    """Every series, suggestions first, then by party name; or those of one status."""
    if status is None:
        cur = conn.execute(_SERIES + _LIVE + _SERIES_GROUP)
    else:
        cur = conn.execute(_SERIES + _LIVE + " AND s.status = ?" + _SERIES_GROUP, (status,))
    return [SeriesRow(*r) for r in cur]


def category_counts(conn: sqlite3.Connection, series_id: int | None = None) -> dict[int, dict[str | None, int]]:
    """For each series (or the one asked for): how many of its rows carry each category key; None is no category."""
    where, params = ("", ()) if series_id is None else (" WHERE s.series_id = ?", (series_id,))
    out: dict[int, dict[str | None, int]] = {}
    for sid, key, n in conn.execute(
            "SELECT s.series_id, t.category_key, COUNT(*) FROM recurring_series_txn s"
            f' JOIN "transaction" t ON t.id = s.transaction_id{where} GROUP BY s.series_id, t.category_key', params):
        out.setdefault(sid, {})[key] = n
    return out


def count_live(conn: sqlite3.Connection, status: str | None = None) -> int:
    """How many live series there are, of one status or of any."""
    if status is None:
        return conn.execute("SELECT count(*) FROM recurring_series WHERE dropped_into_id IS NULL").fetchone()[0]
    return count_series(conn, status)


def count_series(conn: sqlite3.Connection, status: str) -> int:
    """How many live series have this status, without reading their rows."""
    return conn.execute("SELECT count(*) FROM recurring_series WHERE dropped_into_id IS NULL AND status = ?",
                        (status,)).fetchone()[0]


def get_series(conn: sqlite3.Connection, series_id: int) -> SeriesRow | None:
    r = conn.execute(_SERIES + _LIVE + " AND s.id = ?" + _SERIES_GROUP, (series_id,)).fetchone()
    return SeriesRow(*r) if r else None


def set_status(conn: sqlite3.Connection, series_id: int, status: str) -> None:
    """The user's decision, stamped with the time it was made."""
    conn.execute("UPDATE recurring_series SET status = ?, decided_at = ? WHERE id = ?",
                 (status, utc_now(), series_id))


def latest_other(conn: sqlite3.Connection, s: SeriesRow) -> Other | None:
    """The newest payment to the series' party and account, in its direction, that is dated after the series' last
    row but is for another amount, and is in no confirmed series or transfer: the amount has moved."""
    if s.last_date is None:
        return None
    r = conn.execute(
        'SELECT t.txn_date, t.amount_paise FROM "transaction" t'
        " WHERE t.account_id = ? AND t.party_id = ? AND t.direction = ? AND t.amount_paise <> ? AND t.txn_date > ?"
        " AND NOT EXISTS (SELECT 1 FROM recurring_series_txn o JOIN recurring_series c ON c.id = o.series_id"
        "                 WHERE o.transaction_id = t.id AND c.status = 'confirmed')"
        " AND NOT " + _CONFIRMED_TRANSFER + " ORDER BY t.txn_date DESC, t.id DESC LIMIT 1",
        (s.account_id, s.party_id, s.direction, s.expected_amount_paise, s.last_date)).fetchone()
    return Other(*r) if r else None


def attach_to_confirmed(conn: sqlite3.Connection) -> int:
    """Put each row that fits a confirmed series (same account, party, direction and amount) into it, when it is
    in no series yet, in no confirmed transfer, and no other confirmed series fits it too. Returns the rows added."""
    cur = conn.execute(
        "INSERT INTO recurring_series_txn (transaction_id, series_id, account_id, direction)"
        " SELECT t.id, s.id, s.account_id, s.direction FROM recurring_series s"
        ' JOIN "transaction" t ON t.account_id = s.account_id AND t.party_id = s.party_id'
        "  AND t.direction = s.direction AND t.amount_paise = s.expected_amount_paise"
        " WHERE s.status = 'confirmed'"
        " AND NOT EXISTS (SELECT 1 FROM recurring_series_txn o WHERE o.transaction_id = t.id)"
        " AND NOT " + _CONFIRMED_TRANSFER +
        " AND (SELECT COUNT(*) FROM recurring_series c WHERE c.status = 'confirmed' AND c.account_id = s.account_id"
        "      AND c.party_id = s.party_id AND c.direction = s.direction"
        "      AND c.expected_amount_paise = s.expected_amount_paise) = 1")
    return cur.rowcount


def _replace_occurrences(conn: sqlite3.Connection, series_id: int, s: Series) -> None:
    conn.execute("DELETE FROM recurring_series_txn WHERE series_id = ?", (series_id,))
    conn.executemany(
        "INSERT INTO recurring_series_txn (transaction_id, series_id, account_id, direction) VALUES (?, ?, ?, ?)",
        [(t, series_id, s.account_id, s.direction) for t in s.txn_ids])


def save_suggestions(conn: sqlite3.Connection, found: Sequence[Series]) -> Saved:
    """Make the suggested series exactly `found`, all or nothing. A suggestion that is already stored keeps its id
    and gets the new due day and occurrences; one no longer found is removed; the rest are added. Series the user
    confirmed or dismissed are never touched. The caller leaves out `found` series that clash with those."""
    added = kept = 0
    with transaction(conn):
        stored: dict[SeriesKey, int] = {(a, p, d, c, e): i for i, a, p, d, c, e in conn.execute(
            "SELECT id, account_id, party_id, direction, cadence, expected_amount_paise FROM recurring_series"
            " WHERE status = 'suggested' AND dropped_into_id IS NULL")}
        keep = {s.key for s in found}
        folded_into = {r[0] for r in conn.execute(
            "SELECT dropped_into_id FROM recurring_series WHERE dropped_into_id IS NOT NULL")}
        gone = [i for k, i in stored.items() if k not in keep and i not in folded_into]  # a merge's Undo needs it
        conn.executemany("DELETE FROM recurring_series WHERE id = ?", [(i,) for i in gone])
        now = utc_now()
        for s in found:
            series_id = stored.get(s.key)
            if series_id is None:
                cur = conn.execute(
                    "INSERT INTO recurring_series (account_id, party_id, direction, cadence, due_day,"
                    " expected_amount_paise, status, created_at) VALUES (?, ?, ?, ?, ?, ?, 'suggested', ?)",
                    (*s.key[:4], s.due_day, s.expected_amount_paise, now))
                assert cur.lastrowid is not None
                series_id = cur.lastrowid
                added += 1
            else:
                conn.execute("UPDATE recurring_series SET due_day = ? WHERE id = ?", (s.due_day, series_id))
                kept += 1
            _replace_occurrences(conn, series_id, s)
    return Saved(added, kept, len(gone))
