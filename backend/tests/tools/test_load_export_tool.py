"""app.tools.load_export: fill an empty database from a JSON export. All data is invented."""

import json
import sqlite3
from pathlib import Path

import pytest

from app import config
from app.repo import backup as repo
from app.repo.db import connect
from app.services import backup
from app.tools import load_export
from tests.repo.conftest import add_account, add_txn, count


@pytest.fixture
def export(tmp_path: Path) -> Path:
    """An export of a small database: one account, two rows."""
    src = connect(str(tmp_path / "source.db"))
    acc = add_account(src)
    add_txn(src, acc)
    add_txn(src, acc, date="2026-01-06", narration="UPI-TEST TWO")
    path = tmp_path / "export.json"
    backup.write_json(src, path)
    src.close()
    return path


def rows_in(path: Path) -> int:
    conn = sqlite3.connect(path)
    try:
        return conn.execute('SELECT count(*) FROM "transaction"').fetchone()[0]
    finally:
        conn.close()


def test_the_export_loads_into_a_new_database_that_the_tool_creates(export: Path, tmp_path: Path,
                                                                    capsys: pytest.CaptureFixture[str]) -> None:
    new = tmp_path / "new.db"
    assert load_export.main([str(export), "--db", str(new)]) == 0
    out = capsys.readouterr().out
    assert "Loaded 4 rows" in out and "transaction 2" in out and "account 1" in out
    assert rows_in(new) == 2


def test_it_loads_into_the_apps_own_database_by_default(export: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    own = tmp_path / "own.db"
    monkeypatch.setattr(config, "DB_URL", f"sqlite:///{own.as_posix()}")
    assert load_export.main([str(export)]) == 0
    assert rows_in(own) == 2


def test_a_database_that_holds_data_is_left_alone(export: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    full = connect(str(tmp_path / "full.db"))
    add_txn(full, add_account(full))
    full.close()
    assert load_export.main([str(export), "--db", str(tmp_path / "full.db")]) == 1
    assert "Not loaded: the database already holds data" in capsys.readouterr().out
    assert rows_in(tmp_path / "full.db") == 1


def test_a_bad_export_is_reported_and_leaves_no_new_database(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"format": "other"}), encoding="utf-8")
    new = tmp_path / "new.db"
    keep = tmp_path / "new.db.bak"  # a neighbour with a similar name is not the tool's to remove
    keep.write_text("mine")
    assert load_export.main([str(bad), "--db", str(new)]) == 1
    assert "Not loaded: " in capsys.readouterr().out
    assert sorted(p.name for p in tmp_path.glob("*.db*")) == ["new.db.bak"]


def test_a_bad_export_leaves_an_existing_empty_database_in_place(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("not json", encoding="utf-8")
    empty = connect(str(tmp_path / "empty.db"))
    empty.close()
    assert load_export.main([str(bad), "--db", str(tmp_path / "empty.db")]) == 1
    assert (tmp_path / "empty.db").is_file()


def test_a_missing_export_is_reported(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    new = tmp_path / "new.db"
    assert load_export.main([str(tmp_path / "none.json"), "--db", str(new)]) == 1
    assert "No export file" in capsys.readouterr().out and not new.exists()


def test_the_loaded_database_exports_the_same_tables(export: Path, tmp_path: Path) -> None:
    new = tmp_path / "new.db"
    load_export.main([str(export), "--db", str(new)])
    conn = connect(str(new))
    try:
        assert count(conn, "transaction") == 2
        assert [r[0] for r in conn.execute('SELECT id FROM "transaction" ORDER BY id')] == [1, 2]
        assert repo.is_blank(conn) is False
    finally:
        conn.close()
