"""app.tools.reload_categories: categorise every row again from categories.yaml, from the command line. All data is invented."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from app import categorize, config
from app.repo.db import connect
from app.services import rules_mode
from app.tools import reload_categories as tool
from app.tools import rules_import
from tests.repo.conftest import add_account, add_txn

CATS = """
categories:
  - {key: food, label: Food & Dining, kind: expense, keywords: [swiggy]}
  - {key: cash_withdrawal, label: Cash withdrawal, kind: transfer, channels: [ATM], exclude_from_spend: true}
"""
SWIGGY = "UPI-SWIGGY-SWIGGY@YBL-YESB0YBLUPI-428157026989-ORDER"
ATM = "ATM WDL TEST BRANCH 000321"


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sqlite3.Connection]:
    monkeypatch.setattr(config, "DB_URL", f"sqlite:///{(tmp_path / 'tool.db').as_posix()}")
    monkeypatch.setattr(config, "RULES_ENGINE", None)
    f = tmp_path / "categories.yaml"
    f.write_text(CATS, encoding="utf-8")
    monkeypatch.setattr(categorize, "CATEGORIES_FILE", f)
    conn = connect()
    yield conn
    conn.close()


def keys(db: sqlite3.Connection) -> dict[int, tuple[str | None, str]]:
    return {i: (k, s) for i, k, s in db.execute('SELECT id, category_key, category_source FROM "transaction"')}


def test_it_categorises_the_rows_and_says_how_many(db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]) -> None:
    acc = add_account(db)
    a = add_txn(db, acc, narration=SWIGGY)
    b = add_txn(db, acc, narration=ATM, date="2026-01-06")
    assert tool.main([]) == 0
    assert keys(db) == {a: ("food", "rule"), b: ("cash_withdrawal", "rule")}
    out = capsys.readouterr().out
    assert "2 categories" in out and "2 rows looked at, 2 changed" in out
    assert SWIGGY not in out and "SWIGGY" not in out


def test_a_second_run_changes_nothing_and_a_hand_set_row_is_kept(db: sqlite3.Connection,
                                                                capsys: pytest.CaptureFixture[str]) -> None:
    acc = add_account(db)
    add_txn(db, acc, narration=SWIGGY)
    mine = add_txn(db, acc, narration=SWIGGY, date="2026-01-07")
    db.execute('UPDATE "transaction" SET category_key = ?, category_source = ? WHERE id = ?', ("cash_withdrawal", "manual", mine))
    tool.main([])
    capsys.readouterr()
    assert tool.main([]) == 0
    assert "0 changed" in capsys.readouterr().out
    assert keys(db)[mine] == ("cash_withdrawal", "manual")


def test_it_reads_another_file_when_given_one(db: sqlite3.Connection, tmp_path: Path) -> None:
    other = tmp_path / "other.yaml"
    other.write_text(CATS.replace("swiggy", "zomato"), encoding="utf-8")
    acc = add_account(db)
    t = add_txn(db, acc, narration=SWIGGY)
    assert tool.main(["--file", str(other)]) == 0
    assert keys(db)[t] == (None, "none")


def test_a_bad_file_changes_nothing(db: sqlite3.Connection, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    acc = add_account(db)
    t = add_txn(db, acc, narration=SWIGGY)
    tool.main([])
    bad = tmp_path / "bad.yaml"
    bad.write_text(CATS.replace("kind: expense", "kind: spend"), encoding="utf-8")
    capsys.readouterr()
    assert tool.main(["--file", str(bad)]) == 1
    out = capsys.readouterr().out
    assert "unknown kind 'spend'" in out and "Nothing was changed" in out
    assert keys(db)[t] == ("food", "rule")


def test_it_is_refused_when_the_engine_is_db(db: sqlite3.Connection, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rules_import.main(["--db", str(tmp_path / "tool.db"), "--file", str(tmp_path / "categories.yaml")])
    rules_mode.set_mode(db, "db")
    acc = add_account(db)
    t = add_txn(db, acc, narration=SWIGGY)
    capsys.readouterr()
    assert tool.main([]) == 1
    out = capsys.readouterr().out
    assert "Rules page" in out and "Nothing was changed" in out
    assert keys(db)[t] == (None, "none")


def test_in_shadow_mode_it_prints_the_comparison(db: sqlite3.Connection, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rules_import.main(["--db", str(tmp_path / "tool.db"), "--file", str(tmp_path / "categories.yaml")])
    rules_mode.set_mode(db, "shadow")
    acc = add_account(db)
    add_txn(db, acc, narration=SWIGGY)
    add_txn(db, acc, narration=ATM, date="2026-01-06")
    capsys.readouterr()
    assert tool.main([]) == 0
    out = capsys.readouterr().out
    assert "rules shadow: 2 rows compared, 0 differ" in out
    assert "SWIGGY" not in out


def test_shadow_says_when_the_stored_rules_are_not_the_file(db: sqlite3.Connection, tmp_path: Path,
                                                            capsys: pytest.CaptureFixture[str]) -> None:
    rules_import.main(["--db", str(tmp_path / "tool.db"), "--file", str(tmp_path / "categories.yaml")])
    rules_mode.set_mode(db, "shadow")
    (tmp_path / "categories.yaml").write_text(CATS.replace("swiggy", "swiggy, zomato"), encoding="utf-8")
    add_txn(db, add_account(db), narration=SWIGGY)
    capsys.readouterr()
    assert tool.main([]) == 0
    assert "run app.tools.rules_import" in capsys.readouterr().out


def test_a_missing_database_is_reported_not_created(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    missing = tmp_path / "none.db"
    assert tool.main(["--db", str(missing)]) == 1
    assert "No database" in capsys.readouterr().out and not missing.exists()
