"""app.tools.resolve_parties: the one-off pass over rows imported earlier. All data is invented."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from app import config
from app.repo.db import connect
from app.tools import resolve_parties
from tests.repo.conftest import add_account, add_txn, count


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sqlite3.Connection]:
    """The tool opens this database by default; it holds three rows, two of them with a counterparty."""
    monkeypatch.setattr(config, "DB_URL", f"sqlite:///{(tmp_path / 'tool.db').as_posix()}")
    conn = connect()
    acc = add_account(conn)
    add_txn(conn, acc, narration="UPI-TEST SENDER ONE-SENDER1@AXL-UBIN0000001-428157026997-PAYMENT")
    add_txn(conn, acc, date="2026-01-06", narration="NEFT CR-UBIN0000001-TEST SENDER ONE-TEST USER ONE-UBINN5")
    add_txn(conn, acc, date="2026-01-07", narration="ATM WDL TEST BRANCH 000321")
    yield conn
    conn.close()


def given(db: sqlite3.Connection) -> int:
    return db.execute('SELECT count(*) FROM "transaction" WHERE party_id IS NOT NULL').fetchone()[0]


def test_a_dry_run_reports_and_writes_nothing(db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]) -> None:
    assert resolve_parties.main(["--dry-run"]) == 0
    assert "2 rows would be given a party; 1 parties would be made." in capsys.readouterr().out
    assert given(db) == 0 and count(db, "party") == 1 and count(db, "party_alias") == 0


def test_a_run_gives_the_rows_their_party_and_a_second_run_changes_nothing(db: sqlite3.Connection,
                                                                           capsys: pytest.CaptureFixture[str]) -> None:
    assert resolve_parties.main([]) == 0
    assert "2 rows given a party; 1 parties made." in capsys.readouterr().out
    assert given(db) == 2 and count(db, "party") == 2
    assert resolve_parties.main([]) == 0
    assert "0 rows given a party; 0 parties made." in capsys.readouterr().out
    assert count(db, "party") == 2


def test_a_missing_database_is_reported_not_created(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    missing = tmp_path / "none.db"
    assert resolve_parties.main(["--db", str(missing)]) == 1
    assert "No database" in capsys.readouterr().out and not missing.exists()
