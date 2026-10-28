"""app.tools.measure: counts from a copy of the database, read-only. All data is invented."""

import json
import sqlite3
from datetime import date
from pathlib import Path

import pytest

from app.repo.db import connect, latest_version, open_read_only
from app.tools import measure
from tests.repo.conftest import add_account, add_txn

SECRET = "TEST SECRET NARRATION"


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    """A database with two accounts and three rows, one narration that must never be printed."""
    path = tmp_path / "copy.db"
    conn = connect(str(path))
    first = add_account(conn, name="Test Savings Secret")
    second = add_account(conn, name="Test Current Two")
    add_txn(conn, first, narration=SECRET)
    add_txn(conn, first, date="2026-01-06", narration="UPI-TEST MERCHANT ONE")
    add_txn(conn, second, narration="ATM WDL TEST BRANCH 000321")
    conn.close()
    return path


def test_a_write_through_the_read_only_connection_fails(copy: Path) -> None:
    conn = open_read_only(str(copy))
    try:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            conn.execute("DELETE FROM \"transaction\"")
        assert conn.execute('SELECT count(*) FROM "transaction"').fetchone()[0] == 3
    finally:
        conn.close()


def test_a_database_the_app_would_migrate_is_refused_and_left_alone(tmp_path: Path) -> None:
    old = tmp_path / "old.db"
    conn = sqlite3.connect(old)
    conn.execute("CREATE TABLE t (x)")
    conn.execute("PRAGMA user_version = 1")
    conn.commit()
    conn.close()
    before = old.read_bytes()
    with pytest.raises(RuntimeError, match=f"schema 1.*{latest_version()}"):
        open_read_only(str(old))
    assert old.read_bytes() == before


def test_the_report_holds_counts_only(copy: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "out"
    assert measure.main(["transfers", "--db", str(copy), "--out", str(out)]) == 0
    shown = capsys.readouterr().out
    saved = (out / f"measure-{date.today().isoformat()}.json").read_text(encoding="utf-8")
    for text in (shown, saved):
        assert SECRET not in text and "Secret" not in text and "MERCHANT" not in text
    report = json.loads(saved)
    assert report["database"] == {"accounts": 2, "transactions": 3}
    assert "accounts: 2" in shown and "transactions: 3" in shown


def test_the_database_is_not_changed(copy: Path, tmp_path: Path) -> None:
    before = copy.read_bytes()
    measure.main(["transfers", "--db", str(copy), "--out", str(tmp_path / "out")])
    assert copy.read_bytes() == before


def test_a_second_report_on_the_same_day_adds_to_the_file(copy: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    target = out / f"measure-{date.today().isoformat()}.json"
    out.mkdir()
    target.write_text(json.dumps({"database": {"accounts": 0, "transactions": 0}, "recurring": {"suggested": 4}}))
    measure.main(["transfers", "--db", str(copy), "--out", str(out)])
    saved = json.loads(target.read_text(encoding="utf-8"))
    assert saved["recurring"] == {"suggested": 4} and "transfers" in saved and saved["database"]["accounts"] == 2


def test_a_value_that_is_not_a_count_is_refused(tmp_path: Path) -> None:
    with pytest.raises(TypeError, match="counts only"):
        measure.save({"transfers": {"payee": "Test Name"}}, tmp_path)  # type: ignore[dict-item]


def test_a_missing_database_is_reported_not_created(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    missing = tmp_path / "none.db"
    assert measure.main(["transfers", "--db", str(missing), "--out", str(tmp_path / "out")]) == 1
    assert "No database" in capsys.readouterr().out and not missing.exists() and not (tmp_path / "out").exists()


def test_the_database_must_be_named(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        measure.main(["transfers"])
    assert "--db" in capsys.readouterr().err

