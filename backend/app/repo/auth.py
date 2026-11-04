"""The app password (the one app_auth row) and login sessions. Only hashes are stored: the scrypt
hash of the password and the sha256 of each session token. Timestamps are ISO 8601 UTC text in one
format (app.services.auth writes them), so they compare as text."""

import sqlite3
from dataclasses import dataclass

from app.repo.db import transaction

_CREDENTIAL = "scrypt_hash, salt, scrypt_n, scrypt_r, scrypt_p, failed_count, locked_until"
_SESSION = "id, token_hash, created_at, last_seen_at, expires_at"


@dataclass(frozen=True)
class Credential:
    scrypt_hash: str  # hex
    salt: str  # hex
    scrypt_n: int
    scrypt_r: int
    scrypt_p: int
    failed_count: int  # failed attempts since the last good one
    locked_until: str | None  # no attempt is checked before this time


@dataclass(frozen=True)
class Session:
    id: int
    token_hash: str  # sha256 hex of the cookie token
    created_at: str
    last_seen_at: str
    expires_at: str  # the absolute end; the idle end is computed from last_seen_at


@dataclass(frozen=True)
class NewHash:
    scrypt_hash: str
    salt: str
    scrypt_n: int
    scrypt_r: int
    scrypt_p: int


def get_credential(conn: sqlite3.Connection) -> Credential | None:
    row = conn.execute(f"SELECT {_CREDENTIAL} FROM app_auth WHERE id = 1").fetchone()
    return None if row is None else Credential(*row)


def create_credential(conn: sqlite3.Connection, h: NewHash, now: str) -> bool:
    """Set the first password. False when one is already set; it is not replaced."""
    cur = conn.execute(
        "INSERT INTO app_auth (id, scrypt_hash, salt, scrypt_n, scrypt_r, scrypt_p, failed_count, created_at,"
        " changed_at) VALUES (1, ?, ?, ?, ?, ?, 0, ?, ?) ON CONFLICT DO NOTHING",
        (h.scrypt_hash, h.salt, h.scrypt_n, h.scrypt_r, h.scrypt_p, now, now),
    )
    return cur.rowcount == 1


def replace_credential(conn: sqlite3.Connection, h: NewHash, now: str, keep_token_hash: str | None) -> bool:
    """New password, failed attempts cleared, and every session but `keep_token_hash` ended (all of
    them when it is None), as one change. False when no password is set."""
    with transaction(conn):
        cur = conn.execute(
            "UPDATE app_auth SET scrypt_hash = ?, salt = ?, scrypt_n = ?, scrypt_r = ?, scrypt_p = ?,"
            " failed_count = 0, locked_until = NULL, changed_at = ? WHERE id = 1",
            (h.scrypt_hash, h.salt, h.scrypt_n, h.scrypt_r, h.scrypt_p, now),
        )
        if keep_token_hash is None:
            conn.execute("DELETE FROM session")
        else:
            conn.execute("DELETE FROM session WHERE token_hash <> ?", (keep_token_hash,))
    return cur.rowcount == 1


def set_recovery(conn: sqlite3.Connection, h: NewHash, now: str) -> bool:
    """Keep the hash of a recovery code, replacing the one before. False when no password is set."""
    cur = conn.execute(
        "UPDATE app_auth SET recovery_hash = ?, recovery_salt = ?, recovery_scrypt_n = ?, recovery_scrypt_r = ?,"
        " recovery_scrypt_p = ?, recovery_created_at = ? WHERE id = 1",
        (h.scrypt_hash, h.salt, h.scrypt_n, h.scrypt_r, h.scrypt_p, now),
    )
    return cur.rowcount == 1


def clear_recovery(conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE app_auth SET recovery_hash = NULL, recovery_salt = NULL, recovery_scrypt_n = NULL,"
        " recovery_scrypt_r = NULL, recovery_scrypt_p = NULL, recovery_created_at = NULL WHERE id = 1")


def get_recovery(conn: sqlite3.Connection) -> NewHash | None:
    """The stored hash of the recovery code, None while it is off."""
    row = conn.execute("SELECT recovery_hash, recovery_salt, recovery_scrypt_n, recovery_scrypt_r, recovery_scrypt_p"
                       " FROM app_auth WHERE id = 1").fetchone()
    return None if row is None or row[0] is None else NewHash(*row)


def recovery_created_at(conn: sqlite3.Connection) -> str | None:
    """When the recovery code was made; None while it is off."""
    row = conn.execute("SELECT recovery_created_at FROM app_auth WHERE id = 1").fetchone()
    return None if row is None else row[0]


def password_changed_at(conn: sqlite3.Connection) -> str | None:
    """When the password was last set or changed; None before setup."""
    row = conn.execute("SELECT changed_at FROM app_auth WHERE id = 1").fetchone()
    return None if row is None else row[0]


def add_failure(conn: sqlite3.Connection) -> int:
    """Count one failed attempt and return the new count."""
    rows = conn.execute("UPDATE app_auth SET failed_count = failed_count + 1 WHERE id = 1"
                        " RETURNING failed_count").fetchall()  # fetchall ends the statement
    return rows[0][0] if rows else 0


def set_lock(conn: sqlite3.Connection, locked_until: str) -> None:
    conn.execute("UPDATE app_auth SET locked_until = ? WHERE id = 1", (locked_until,))


def clear_failures(conn: sqlite3.Connection) -> None:
    conn.execute("UPDATE app_auth SET failed_count = 0, locked_until = NULL WHERE id = 1")


def create_session(conn: sqlite3.Connection, token_hash: str, now: str, expires_at: str) -> None:
    conn.execute("INSERT INTO session (token_hash, created_at, last_seen_at, expires_at) VALUES (?, ?, ?, ?)",
                 (token_hash, now, now, expires_at))


def set_session_expiry(conn: sqlite3.Connection, max_seconds: int) -> None:
    """Give every open session its absolute end from when it began, so a changed limit applies to it too. The
    text has the one format the app writes."""
    conn.execute("UPDATE session SET expires_at = strftime('%Y-%m-%dT%H:%M:%S+00:00', created_at, ?)",
                 (f"+{max_seconds} seconds",))


def get_session(conn: sqlite3.Connection, token_hash: str) -> Session | None:
    row = conn.execute(f"SELECT {_SESSION} FROM session WHERE token_hash = ?", (token_hash,)).fetchone()
    return None if row is None else Session(*row)


def touch_session(conn: sqlite3.Connection, session_id: int, now: str) -> None:
    conn.execute("UPDATE session SET last_seen_at = ? WHERE id = ?", (now, session_id))


def delete_session(conn: sqlite3.Connection, token_hash: str) -> None:
    conn.execute("DELETE FROM session WHERE token_hash = ?", (token_hash,))


def purge_sessions(conn: sqlite3.Connection, now: str, idle_since: str) -> int:
    """Drop sessions past their absolute end or not seen since `idle_since`."""
    return conn.execute("DELETE FROM session WHERE expires_at <= ? OR last_seen_at <= ?",
                        (now, idle_since)).rowcount
