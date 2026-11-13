"""Guesses that arrive together are counted before they are checked, so the lockout limit holds. Invented data."""

import sqlite3
import threading

import pytest

from app import config
from app.repo.db import connect
from app.services import auth
from app.services.auth import LockedOut, WrongPassword

PASSWORD = "right-pass-phrase-1"
GUESSES = 12


def test_parallel_wrong_guesses_are_checked_no_more_than_the_limit_allows(db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    auth.setup(db, PASSWORD)
    checked = []
    lock = threading.Lock()

    def counting(secret: str, _: object) -> bool:
        with lock:
            checked.append(secret)
        return secret == PASSWORD

    monkeypatch.setattr(auth, "_matches", counting)
    outcomes: list[str] = []
    start = threading.Barrier(GUESSES)

    def guess() -> None:
        conn = connect()
        try:
            start.wait(20)
            auth.login(conn, "wrong")
            outcomes.append("in")
        except WrongPassword:
            outcomes.append("wrong")
        except LockedOut:
            outcomes.append("locked")
        finally:
            conn.close()

    threads = [threading.Thread(target=guess) for _ in range(GUESSES)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    allowed = config.LOGIN_FAILURES_BEFORE_WAIT + 1  # the guess that earns the first wait is still checked
    assert len(checked) <= allowed
    assert outcomes.count("wrong") <= allowed and outcomes.count("in") == 0
    assert outcomes.count("locked") >= GUESSES - allowed
    assert db.execute("SELECT failed_count FROM app_auth").fetchone()[0] == len(checked)


def test_the_right_password_clears_what_the_attempt_reserved(db: sqlite3.Connection) -> None:
    auth.setup(db, PASSWORD)
    for _ in range(2):
        with pytest.raises(WrongPassword):
            auth.login(db, "wrong")
    assert db.execute("SELECT failed_count FROM app_auth").fetchone()[0] == 2
    auth.login(db, PASSWORD)
    assert db.execute("SELECT failed_count, locked_until FROM app_auth").fetchone() == (0, None)


def test_a_guess_is_counted_even_when_the_check_never_finishes(db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    auth.setup(db, PASSWORD)

    def dies(*_: object) -> bool:
        raise MemoryError

    monkeypatch.setattr(auth, "_matches", dies)
    with pytest.raises(MemoryError):
        auth.login(db, "x")
    assert db.execute("SELECT failed_count FROM app_auth").fetchone()[0] == 1
