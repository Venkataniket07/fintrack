"""The app_setting rows: numbers the person sets on the Settings page. A missing key means the default in
app.config, which the service applies."""

import sqlite3

from app.repo.db import transaction


def get_all(conn: sqlite3.Connection) -> dict[str, int]:
    return {k: v for k, v in conn.execute("SELECT key, value FROM app_setting")}


def set_many(conn: sqlite3.Connection, values: dict[str, int]) -> None:
    """All of them or none; it joins a larger transaction."""
    with transaction(conn):
        conn.executemany(
            "INSERT INTO app_setting (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            values.items(),
        )
