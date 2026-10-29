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


CODE = auth.NewHash("e" * 64, "f" * 32, 16384, 8, 1)


def recovery(db: sqlite3.Connection) -> tuple[object, ...]:
    return tuple(db.execute("SELECT recovery_hash, recovery_salt, recovery_scrypt_n, recovery_scrypt_r,"
                            " recovery_scrypt_p, recovery_created_at FROM app_auth").fetchone())


def test_the_recovery_code_starts_off(two_sessions: sqlite3.Connection) -> None:
    assert auth.recovery_created_at(two_sessions) is None
    assert recovery(two_sessions) == (None,) * 6


def test_a_recovery_hash_is_kept_with_its_salt_costs_and_time_and_replaces_the_one_before(
    two_sessions: sqlite3.Connection,
) -> None:
    assert auth.set_recovery(two_sessions, CODE, NOW)
    assert recovery(two_sessions) == ("e" * 64, "f" * 32, 16384, 8, 1, NOW)
    assert auth.recovery_created_at(two_sessions) == NOW
    assert auth.set_recovery(two_sessions, NEW, LATER)
    assert recovery(two_sessions) == ("c" * 64, "d" * 32, 16384, 8, 1, LATER)


def test_clearing_the_recovery_code_empties_all_six_and_is_harmless_when_off(two_sessions: sqlite3.Connection) -> None:
    auth.set_recovery(two_sessions, CODE, NOW)
    auth.clear_recovery(two_sessions)
    assert recovery(two_sessions) == (None,) * 6 and auth.recovery_created_at(two_sessions) is None
    auth.clear_recovery(two_sessions)


def test_no_recovery_code_can_be_made_before_a_password_is_set(db: sqlite3.Connection) -> None:
    assert not auth.set_recovery(db, CODE, NOW)
    assert auth.recovery_created_at(db) is None


def test_changing_the_password_leaves_the_recovery_code_alone(two_sessions: sqlite3.Connection) -> None:
    auth.set_recovery(two_sessions, CODE, NOW)
    auth.replace_credential(two_sessions, NEW, LATER, keep_token_hash=MINE)
    assert recovery(two_sessions) == ("e" * 64, "f" * 32, 16384, 8, 1, NOW)


def test_the_stored_recovery_hash_can_be_read_back_whole(two_sessions: sqlite3.Connection) -> None:
    assert auth.get_recovery(two_sessions) is None
    auth.set_recovery(two_sessions, CODE, NOW)
    assert auth.get_recovery(two_sessions) == CODE
    auth.clear_recovery(two_sessions)
    assert auth.get_recovery(two_sessions) is None
