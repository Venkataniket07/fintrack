"""Replacing the password and ending sessions is one change, alone or inside a larger transaction. Invented data."""

import sqlite3

import pytest

from app.repo import auth
from app.repo.db import transaction
from tests.repo.conftest import NOW

OLD = auth.NewHash("a" * 64, "b" * 32, 16384, 8, 1)
NEW = auth.NewHash("c" * 64, "d" * 32, 16384, 8, 1)
LATER = "2026-01-02T00:00:00+00:00"
MINE, THEIRS = "1" * 64, "2" * 64  # session token hashes


def hash_of(db: sqlite3.Connection) -> str:
    credential = auth.get_credential(db)
    assert credential is not None
    return credential.scrypt_hash


def sessions(db: sqlite3.Connection) -> list[str]:
    return [r[0] for r in db.execute("SELECT token_hash FROM session ORDER BY id")]


@pytest.fixture
def two_sessions(db: sqlite3.Connection) -> sqlite3.Connection:
    assert auth.create_credential(db, OLD, NOW)
    auth.create_session(db, MINE, NOW, LATER)
    auth.create_session(db, THEIRS, NOW, LATER)
    return db


def test_the_password_changes_and_only_the_kept_session_stays(two_sessions: sqlite3.Connection) -> None:
    assert auth.replace_credential(two_sessions, NEW, LATER, keep_token_hash=MINE)
    assert hash_of(two_sessions) == NEW.scrypt_hash and sessions(two_sessions) == [MINE]


def test_with_no_session_kept_every_session_ends(two_sessions: sqlite3.Connection) -> None:
    assert auth.replace_credential(two_sessions, NEW, LATER, keep_token_hash=None)
    assert sessions(two_sessions) == []


def test_it_joins_a_larger_transaction_and_goes_with_it(two_sessions: sqlite3.Connection) -> None:
    with pytest.raises(RuntimeError):
        with transaction(two_sessions):
            assert auth.replace_credential(two_sessions, NEW, LATER, keep_token_hash=MINE)
            raise RuntimeError("the caller's later step failed")
    assert hash_of(two_sessions) == OLD.scrypt_hash and sessions(two_sessions) == [MINE, THEIRS]


def test_a_failure_part_way_undoes_the_whole_change(two_sessions: sqlite3.Connection) -> None:
    two_sessions.execute("CREATE TRIGGER stop BEFORE DELETE ON session BEGIN SELECT RAISE(ABORT, 'stop'); END")
    with pytest.raises(sqlite3.DatabaseError, match="stop"):
        auth.replace_credential(two_sessions, NEW, LATER, keep_token_hash=MINE)
    assert hash_of(two_sessions) == OLD.scrypt_hash and sessions(two_sessions) == [MINE, THEIRS]
    assert not two_sessions.in_transaction
