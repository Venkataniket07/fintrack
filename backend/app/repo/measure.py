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
