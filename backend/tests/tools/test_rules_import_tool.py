"""app.tools.rules_import: categories.yaml into the database. All data is invented."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from app import config
from app.repo import rules as repo
from app.repo.db import connect
from app.tools import rules_import
from tests.repo.conftest import add_account, add_txn

CATS = ("categories:\n  - key: food\n    label: Food\n    kind: expense\n    keywords: [swiggy]\n"
        "  - key: salary\n    label: Salary\n    kind: income\n    keywords: [payroll]\n")


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sqlite3.Connection]:
    monkeypatch.setattr(config, "DB_URL", f"sqlite:///{(tmp_path / 'tool.db').as_posix()}")
    conn = connect()
    yield conn
    conn.close()


@pytest.fixture
def cats(tmp_path: Path) -> Path:
    p = tmp_path / "cats.yaml"
    p.write_text(CATS, encoding="utf-8")
    return p


def versions(conn: sqlite3.Connection) -> list[tuple[int, str]]:
    return [(i.version, i.state) for i in repo.list_infos(conn)]


def test_a_run_stores_the_file_as_the_active_ruleset(db: sqlite3.Connection, cats: Path,
                                                      capsys: pytest.CaptureFixture[str]) -> None:
    assert rules_import.main(["--file", str(cats)]) == 0
    assert "Ruleset v1 stored and active: 2 categories, 2 rules." in capsys.readouterr().out
    assert versions(db) == [(1, "active")]


def test_a_second_run_changes_nothing(db: sqlite3.Connection, cats: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rules_import.main(["--file", str(cats)])
    capsys.readouterr()
    assert rules_import.main(["--file", str(cats)]) == 0
    assert "already holds these rules" in capsys.readouterr().out
    assert versions(db) == [(1, "active")]


def test_changed_rules_are_stored_as_a_draft(db: sqlite3.Connection, cats: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rules_import.main(["--file", str(cats)])
    cats.write_text(CATS.replace("swiggy", "zomato"), encoding="utf-8")
    capsys.readouterr()
    assert rules_import.main(["--file", str(cats)]) == 0
    assert "stored as a draft" in capsys.readouterr().out
    assert versions(db) == [(2, "draft"), (1, "active")]


def test_a_dry_run_says_what_would_happen_and_stores_nothing(db: sqlite3.Connection, cats: Path,
                                                             capsys: pytest.CaptureFixture[str]) -> None:
    assert rules_import.main(["--file", str(cats), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "Dry run, nothing stored" in out and "Ruleset v1 stored and active" in out
    assert versions(db) == []
    assert rules_import.main(["--file", str(cats)]) == 0
    assert versions(db) == [(1, "active")]


def test_a_bad_file_is_refused_with_its_line_and_nothing_is_written(db: sqlite3.Connection, cats: Path,
                                                                    capsys: pytest.CaptureFixture[str]) -> None:
    cats.write_text(CATS.replace("income", "bogus"), encoding="utf-8")
    assert rules_import.main(["--file", str(cats)]) == 1
    out = capsys.readouterr().out
    assert "cats.yaml has a problem on line 6" in out and "Nothing was changed" in out
    assert versions(db) == []


def test_rows_outside_the_rules_are_counted_not_named(db: sqlite3.Connection, cats: Path,
                                                      capsys: pytest.CaptureFixture[str]) -> None:
    acc = add_account(db)
    t = add_txn(db, acc)
    db.execute('UPDATE "transaction" SET category_key = ?, category_source = ? WHERE id = ?', ("old_one", "manual", t))
    assert rules_import.main(["--file", str(cats)]) == 0
    out = capsys.readouterr().out
    assert "1 stored rows have a category these rules do not have" in out and "old_one" not in out
    assert db.execute('SELECT category_key, category_source FROM "transaction"').fetchone() == ("old_one", "manual")


def test_the_shipped_file_is_the_default(db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]) -> None:
    assert rules_import.main([]) == 0
    assert "Ruleset v1 stored and active" in capsys.readouterr().out
    assert versions(db) == [(1, "active")]


def test_a_missing_database_is_reported_not_created(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    missing = tmp_path / "none.db"
    assert rules_import.main(["--db", str(missing)]) == 1
    assert "No database" in capsys.readouterr().out and not missing.exists()


def test_activate_replaces_the_active_ruleset(db: sqlite3.Connection, cats: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rules_import.main(["--file", str(cats)])
    cats.write_text(CATS.replace("swiggy", "zomato"), encoding="utf-8")
    capsys.readouterr()
    assert rules_import.main(["--file", str(cats), "--activate"]) == 0
    assert "now the active one" in capsys.readouterr().out
    assert versions(db) == [(2, "active"), (1, "retired")]
