"""Read-only counts for the measure tool. Every function returns numbers, never a name, amount or narration."""

import sqlite3

Counts = dict[str, int | float]


def database_counts(conn: sqlite3.Connection) -> Counts:
    return {
        "accounts": conn.execute("SELECT count(*) FROM account").fetchone()[0],
        "transactions": conn.execute('SELECT count(*) FROM "transaction"').fetchone()[0],
    }

