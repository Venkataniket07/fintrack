"""app.tools.jobs_mode: show or save who does a piece of background work. All data is invented."""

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
    monkeypatch.setattr(config, "JOBS_RULES_APPLY", None)
    conn = connect()
    yield conn
    conn.close()


def test_with_no_name_it_shows_every_flag_at_its_default(db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]) -> None:
    assert tool.main([]) == 0
    assert capsys.readouterr().out.splitlines() == ["Steps after an import run in: thread.",
                                                    "A rules apply, resume or undo runs in: request."]


def test_it_saves_one_flag_and_leaves_the_other(db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]) -> None:
    assert tool.main(["after_import", "jobs"]) == 0
    assert capsys.readouterr().out.strip() == "Steps after an import run in: jobs."
    assert jobs_mode.mode(db) == "jobs" and jobs_mode.mode(db, jobs_mode.RULES_APPLY) == "request"
    assert tool.main(["rules_apply", "jobs"]) == 0
    assert "runs in: jobs." in capsys.readouterr().out
    assert tool.main(["rules_apply"]) == 0 and "runs in: jobs." in capsys.readouterr().out
    assert tool.main(["after_import", "thread"]) == 0 and jobs_mode.mode(db) == "thread"
    assert jobs_mode.mode(db, jobs_mode.RULES_APPLY) == "jobs"


def test_a_mode_the_flag_does_not_have_is_refused(db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]) -> None:
    assert tool.main(["rules_apply", "thread"]) == 1
    assert "Nothing was changed" in capsys.readouterr().out
    assert jobs_mode.mode(db, jobs_mode.RULES_APPLY) == "request"


def test_a_mode_without_a_name_is_refused(db: sqlite3.Connection) -> None:
    with pytest.raises(SystemExit):
        tool.main(["jobs"])


def test_it_says_when_the_environment_decides(db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch,
                                              capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(config, "JOBS_AFTER_IMPORT", "thread")
    assert tool.main(["after_import", "jobs"]) == 0
    out = capsys.readouterr().out
    assert "run in: thread." in out and "FINTRACK_JOBS_AFTER_IMPORT is set" in out


def test_a_missing_database_is_reported_not_created(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    missing = tmp_path / "none.db"
    assert tool.main(["after_import", "jobs", "--db", str(missing)]) == 1
    assert "Nothing was changed" in capsys.readouterr().out and not missing.exists()
