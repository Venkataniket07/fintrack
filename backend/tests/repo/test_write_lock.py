"""A write transaction takes the write lock when it begins, and waits for it for a stated time. Invented data."""

import sqlite3
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from app import config
from app.repo.db import connect, transaction


@pytest.fixture
def two(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[sqlite3.Connection, sqlite3.Connection]]:
    monkeypatch.setattr(config, "DB_BUSY_SECONDS", 0.3)
    url = f"sqlite:///{(tmp_path / 'lock.db').as_posix()}"
    a, b = connect(url), connect(url)
    yield a, b
    a.close()
    b.close()


def test_the_wait_for_a_lock_is_the_configured_one(two: tuple[sqlite3.Connection, sqlite3.Connection]) -> None:
    assert two[0].execute("PRAGMA busy_timeout").fetchone()[0] == 300


def test_a_transaction_that_only_reads_still_holds_the_write_lock_from_its_start(two: tuple[sqlite3.Connection, sqlite3.Connection]) -> None:
    a, b = two
    with transaction(a):
        a.execute("SELECT count(*) FROM account").fetchone()  # a read: a deferred BEGIN would not lock yet
        started = time.monotonic()
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            with transaction(b):
                pytest.fail("entered while the other held the lock")
        assert 0.2 < time.monotonic() - started < 5  # it waited its 0.3 s first


def test_a_waiting_transaction_goes_ahead_when_the_lock_is_released(two: tuple[sqlite3.Connection, sqlite3.Connection]) -> None:
    import threading

    a, b = two
    b.execute("PRAGMA busy_timeout = 5000")
    entered = threading.Event()

    def later() -> None:
        with transaction(b):
            entered.set()

    with transaction(a):
        t = threading.Thread(target=later)
        t.start()
        time.sleep(0.2)
        assert not entered.is_set()
    t.join(10)
    assert entered.is_set()


def test_a_nested_transaction_is_still_a_savepoint(two: tuple[sqlite3.Connection, sqlite3.Connection]) -> None:
    a, _ = two
    with transaction(a):
        with pytest.raises(RuntimeError):
            with transaction(a):
                raise RuntimeError("inner")
        assert a.in_transaction
    assert not a.in_transaction
