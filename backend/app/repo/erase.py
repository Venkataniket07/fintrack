"""Erase all data: every row gone and the file compacted. The one writer that empties the database."""

import sqlite3

from app.repo.backup import table_names
from app.repo.db import transaction


def erase_all_rows(conn: sqlite3.Connection) -> None:
    """Every row of every table, then the `self` party a new database starts with. Freed pages are zeroed and the
    file compacted, so the old rows are not left in it."""
    conn.execute("PRAGMA secure_delete = ON")
    conn.execute("PRAGMA foreign_keys = OFF")  # a RESTRICT key cannot be deferred, and every row goes anyway
    try:
        with transaction(conn):
            for table in table_names(conn):
                conn.execute(f'DELETE FROM "{table}"')  # names come from sqlite_master
            conn.execute("INSERT INTO party (kind, name) VALUES ('self', 'Self')")
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("VACUUM")
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
