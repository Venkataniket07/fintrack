"""app.tools.rules_mode: show or save which engine categorises. All data is invented."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from app import config
from app.repo.db import connect
from app.services import rules_mode
from app.tools import rules_mode as tool


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sqlite3.Connection]:
    monkeypatch.setattr(config, "DB_URL", f"sqlite:///{(tmp_path / 'tool.db').as_posix()}")
    monkeypatch.setattr(config, "RULES_ENGINE", None)
    conn = connect()
    yield conn
    conn.close()


def test_it_shows_legacy_on_a_fresh_database(db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]) -> None:
    assert tool.main([]) == 0
    assert capsys.readouterr().out.strip() == "Rules engine: legacy."


def test_it_saves_the_mode_and_shows_it_later(db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]) -> None:
    assert tool.main(["shadow"]) == 0
    assert "Rules engine: shadow." in capsys.readouterr().out
    assert rules_mode.mode(db) == "shadow"
    assert tool.main([]) == 0
    assert "Rules engine: shadow." in capsys.readouterr().out
    assert tool.main(["legacy"]) == 0 and rules_mode.mode(db) == "legacy"


def test_db_is_not_a_mode_yet(db: sqlite3.Connection) -> None:
    with pytest.raises(SystemExit):
        tool.main(["db"])
    assert rules_mode.mode(db) == "legacy"


def test_it_says_when_the_environment_decides(db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch,
                                              capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(config, "RULES_ENGINE", "shadow")
    assert tool.main(["legacy"]) == 0
    out = capsys.readouterr().out
    assert "Rules engine: shadow." in out and "FINTRACK_RULES_ENGINE is set and decides" in out


def test_a_missing_database_is_reported_not_created(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    missing = tmp_path / "none.db"
    assert tool.main(["shadow", "--db", str(missing)]) == 1
    assert "No database" in capsys.readouterr().out and not missing.exists()
