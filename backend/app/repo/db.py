"""The one place a database connection is opened."""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from app import config

SCHEMA = Path(__file__).resolve().parents[2] / "schema.sql"
SCHEMA_VERSION = 1  # the PRAGMA user_version that schema.sql sets
_SQLITE = "sqlite:///"

Connection = sqlite3.Connection  # for type hints above the repo layer, which never imports sqlite3


def db_path(url: str) -> str:
    """`sqlite:///<path>` or a bare file path -> the path sqlite3 opens."""
    if url.startswith(_SQLITE):
        url = url.removeprefix(_SQLITE)
    elif "://" in url:
        raise ValueError(f"unsupported database URL scheme: {url.partition('://')[0]}")
    if not url:
        raise ValueError("empty database path")  # sqlite3 would open a throwaway temp DB
    return url


def utc_now() -> str:
    """Timestamp for created_at columns: ISO 8601, UTC. The schema has no default."""
    return datetime.now(UTC).isoformat()


def require_paise(value: object, what: str) -> int:
    """`value` as an int; a float, string or bool is a bug, not an amount (bool is an int subclass)."""
    if type(value) is not int:
        raise TypeError(f"{what} must be integer paise")
    return value


def clean_name(name: str) -> str:
    """Trim a display name; blank is refused (the schema only rejects the empty string)."""
    name = name.strip()
    if not name:
        raise ValueError("name must not be blank")
    return name


def connect(url: str | None = None) -> sqlite3.Connection:
    """Open the database, building it from schema.sql when it is new.

    Autocommit (isolation_level=None): repo functions open their own BEGIN, so no write is left in
    an implicit transaction. A newer schema, or an unversioned database that already has tables
    (such as the old app's ref_test.db), is refused and left untouched.
    """
    conn = sqlite3.connect(db_path(url or config.DB_URL), isolation_level=None)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise RuntimeError(f"database schema {version} is newer than this app ({SCHEMA_VERSION})")
        if version == 0 and conn.execute("SELECT count(*) FROM sqlite_master").fetchone()[0]:
            raise RuntimeError("not a FinTrack v2 database: it has tables but no schema version")
        conn.execute("PRAGMA journal_mode = WAL")
        if version == 0:
            conn.executescript(SCHEMA.read_text(encoding="utf-8"))  # one transaction, see schema.sql
    except BaseException:
        conn.close()
        raise
    return conn
