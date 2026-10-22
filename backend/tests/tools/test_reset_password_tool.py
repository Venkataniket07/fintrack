"""app.tools.reset_password: a new password without the old one, data untouched. All data is invented."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from app import config
from app.repo import accounts, parties
from app.repo.db import connect
from app.services import auth
from app.tools import reset_password

OLD = "old-pass-phrase-1"
NEW = "brand-new-pass-phrase"
DATA = ("party", "account", "import", '"transaction"')


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sqlite3.Connection]:
    """The tool opens this database by default; OLD is the password and one account exists."""
    monkeypatch.setattr(config, "DB_URL", f"sqlite:///{(tmp_path / 'tool.db').as_posix()}")
    conn = connect()
    accounts.create_account(conn, parties.get_self_party(conn).id, "savings", "Test account", "HDFC")
    auth.setup(conn, OLD)
    yield conn
    conn.close()


def typed(monkeypatch: pytest.MonkeyPatch, *answers: str) -> None:
    """Answer the password prompts in order."""
    it = iter(answers)
    monkeypatch.setattr(reset_password, "getpass", lambda *_: next(it))


def counts(db: sqlite3.Connection) -> dict[str, int]:
    return {t: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in DATA}


def login_ok(db: sqlite3.Connection, password: str) -> bool:
    try:
        auth.login(db, password)
    except auth.WrongPassword:
        return False
    return True


def test_the_new_password_works_and_the_old_one_fails(db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch,
                                                     capsys: pytest.CaptureFixture[str]) -> None:
    before = counts(db)
    typed(monkeypatch, NEW, NEW)
    assert reset_password.main([]) == 0
    assert not login_ok(db, OLD)
    assert login_ok(db, NEW)
    assert counts(db) == before and before["account"] == 1
    out = capsys.readouterr().out
    assert NEW not in out and OLD not in out


def test_every_session_ends(db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    token = auth.login(db, OLD)
    assert auth.session_valid(db, token)
    typed(monkeypatch, NEW, NEW)
    assert reset_password.main([]) == 0
    assert not auth.session_valid(db, token)
    assert db.execute("SELECT count(*) FROM session").fetchone()[0] == 0


def test_a_lockout_is_cleared(db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    for _ in range(5):
        assert not login_ok(db, "not-the-password")
    assert db.execute("SELECT locked_until FROM app_auth").fetchone()[0] is not None
    typed(monkeypatch, NEW, NEW)
    assert reset_password.main([]) == 0
    assert db.execute("SELECT failed_count, locked_until FROM app_auth").fetchone() == (0, None)
    assert login_ok(db, NEW)


@pytest.mark.parametrize("answers", [(NEW, NEW + "x"), ("short", "short")])
def test_bad_input_changes_nothing(db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch,
                                   answers: tuple[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    token = auth.login(db, OLD)
    typed(monkeypatch, *answers)
    assert reset_password.main([]) == 1
    assert "Nothing was changed" in capsys.readouterr().out
    assert auth.session_valid(db, token)
    assert login_ok(db, OLD)


def test_no_password_set_yet(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                             capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "fresh.db"
    connect(str(path)).close()
    typed(monkeypatch, NEW, NEW)
    assert reset_password.main(["--db", str(path)]) == 1
    assert "No password is set" in capsys.readouterr().out
    conn = connect(str(path))
    assert conn.execute("SELECT count(*) FROM app_auth").fetchone()[0] == 0
    conn.close()


def test_a_missing_database_is_not_created(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                           capsys: pytest.CaptureFixture[str]) -> None:
    missing = tmp_path / "nope.db"
    typed(monkeypatch)  # any prompt would run out of answers
    assert reset_password.main(["--db", str(missing)]) == 1
    assert not missing.exists()
    assert "No database" in capsys.readouterr().out
