"""app.tools.jobs_mode: show or save who runs the steps after an import. All data is invented."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from app import config
from app.repo.db import connect
from app.services import jobs_mode
from app.tools import jobs_mode as tool


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sqlite3.Connection]:
    monkeypatch.setattr(config, "DB_URL", f"sqlite:///{(tmp_path / 'tool.db').as_posix()}")
    monkeypatch.setattr(config, "JOBS_AFTER_IMPORT", None)
    conn = connect()
    yield conn
    conn.close()


def test_it_shows_thread_on_a_fresh_database(db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]) -> None:
    assert tool.main([]) == 0
    assert capsys.readouterr().out.strip() == "Steps after an import run in: thread."


def test_it_saves_the_mode_and_shows_it_later(db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]) -> None:
    assert tool.main(["jobs"]) == 0
    assert "run in: jobs." in capsys.readouterr().out
    assert jobs_mode.mode(db) == "jobs"
    assert tool.main([]) == 0
    assert "run in: jobs." in capsys.readouterr().out
    assert tool.main(["thread"]) == 0 and jobs_mode.mode(db) == "thread"


def test_it_says_when_the_environment_decides(db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch,
                                              capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(config, "JOBS_AFTER_IMPORT", "thread")
    assert tool.main(["jobs"]) == 0
    out = capsys.readouterr().out
    assert "run in: thread." in out and "FINTRACK_JOBS_AFTER_IMPORT is set" in out


def test_a_missing_database_is_reported_not_created(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    missing = tmp_path / "none.db"
    assert tool.main(["jobs", "--db", str(missing)]) == 1
    assert "Nothing was changed" in capsys.readouterr().out and not missing.exists()
