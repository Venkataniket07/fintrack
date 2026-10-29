"""The app_setting rows and the open logins' absolute end. Invented data."""

import sqlite3

import pytest

from app.repo import auth, settings
from app.repo.db import transaction
from tests.repo.conftest import NOW

MINE, THEIRS = "1" * 64, "2" * 64  # session token hashes


def test_nothing_is_stored_until_something_is_saved(db: sqlite3.Connection) -> None:
    assert settings.get_all(db) == {}


def test_values_are_saved_and_a_later_save_replaces_them(db: sqlite3.Connection) -> None:
    settings.set_many(db, {"a": 1, "b": 2})
    settings.set_many(db, {"b": 3})
    assert settings.get_all(db) == {"a": 1, "b": 3}


def test_a_save_joins_a_larger_transaction_and_goes_with_it(db: sqlite3.Connection) -> None:
    with pytest.raises(RuntimeError):
        with transaction(db):
            settings.set_many(db, {"a": 1})
            raise RuntimeError("the caller's later step failed")
    assert settings.get_all(db) == {}


def test_a_key_is_not_empty_and_a_value_is_a_number(db: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        settings.set_many(db, {"": 1})
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO app_setting (key, value) VALUES ('a', NULL)")


def test_every_open_login_gets_its_end_from_when_it_began(db: sqlite3.Connection) -> None:
    assert auth.create_credential(db, auth.NewHash("a" * 64, "b" * 32, 16384, 8, 1), NOW)
    auth.create_session(db, MINE, "2026-01-01T09:00:00+00:00", "2026-01-01T21:00:00+00:00")
    auth.create_session(db, THEIRS, "2026-01-01T09:30:15+00:00", "2026-01-01T21:30:15+00:00")
    auth.set_session_expiry(db, 3600)
    ends = dict(db.execute("SELECT token_hash, expires_at FROM session"))
    assert ends == {MINE: "2026-01-01T10:00:00+00:00", THEIRS: "2026-01-01T10:30:15+00:00"}
