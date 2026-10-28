"""Read-only counts for the measure tool. Every function returns numbers, never a name, amount or narration."""

import sqlite3

Counts = dict[str, int | float]


def database_counts(conn: sqlite3.Connection) -> Counts:
    return {
        "accounts": conn.execute("SELECT count(*) FROM account").fetchone()[0],
        "transactions": conn.execute('SELECT count(*) FROM "transaction"').fetchone()[0],
    }


def transfer_link_counts(conn: sqlite3.Connection) -> Counts:
    """Links the matcher made, by status, and the links the user made by hand (what the matcher missed)."""
    by_status = dict(conn.execute("SELECT status, count(*) FROM transfer_link WHERE source = 'matcher' GROUP BY status"))
    manual = conn.execute("SELECT count(*) FROM transfer_link WHERE source = 'manual' AND status = 'confirmed'")
    return {"suggested": by_status.get("suggested", 0), "confirmed": by_status.get("confirmed", 0),
            "rejected": by_status.get("rejected", 0), "manual_links": manual.fetchone()[0]}


def confirmed_pair_counts(conn: sqlite3.Connection) -> Counts:
    """Two-sided confirmed links, and how many have the same non-blank reference number on both rows."""
    row = conn.execute(
        "SELECT count(*), coalesce(sum(nullif(trim(d.ref_no), '') = nullif(trim(c.ref_no), '')), 0)"
        ' FROM transfer_link l JOIN "transaction" d ON d.id = l.debit_txn_id JOIN "transaction" c ON c.id = l.credit_txn_id'
        " WHERE l.status = 'confirmed'").fetchone()
    return {"confirmed_pairs": row[0], "confirmed_shared_ref": row[1]}


def series_counts(conn: sqlite3.Connection) -> Counts:
    """Recurring series by decision. The detector makes every series, so there is no source to split on."""
    by_status = dict(conn.execute("SELECT status, count(*) FROM recurring_series GROUP BY status"))
    return {status: by_status.get(status, 0) for status in ("suggested", "confirmed", "dismissed")}
