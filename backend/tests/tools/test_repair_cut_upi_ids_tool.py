"""app.tools.repair_cut_upi_ids: rows stored under a UPI ID the old parser cut short. All data is invented."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from app import config
from app.repo.db import connect
from app.tools import repair_cut_upi_ids
from tests.repo.conftest import add_account, add_party, add_txn, insert

ASHA = "UPI-ASHA TEST-9000000001-2@AXL-UBIN0000001-428157026997-PAYMENT"
RANI = "UPI-RANI TEST-9000000002-2@AXL-UBIN0000001-428157026998-PAYMENT"


def alias(conn: sqlite3.Connection, party: int, kind: str, value: str, source: str = "auto") -> None:
    insert(conn, "INSERT INTO party_alias (party_id, kind, value, source) VALUES (?, ?, ?, ?)",
           (party, kind, value, source))


def give(conn: sqlite3.Connection, txn: int, party: int, source: str = "auto") -> None:
    conn.execute('UPDATE "transaction" SET party_id = ?, party_source = ? WHERE id = ?', (party, source, txn))


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sqlite3.Connection]:
    """One payee that the old parser made out of two people who share the suffix `-2`, and a third row of the
    second person whose payee was chosen by hand."""
    monkeypatch.setattr(config, "DB_URL", f"sqlite:///{(tmp_path / 'tool.db').as_posix()}")
    conn = connect()
    acc = add_account(conn)
    both = add_party(conn, "Asha Test")
    alias(conn, both, "vpa", "2@axl")
    alias(conn, both, "name", "asha test")
    conn.execute("UPDATE party SET kind = 'merchant' WHERE id = ?", (both,))
    give(conn, add_txn(conn, acc, date="2026-01-05", narration=ASHA), both)
    give(conn, add_txn(conn, acc, date="2026-01-06", narration=RANI), both)
    give(conn, add_txn(conn, acc, date="2026-01-07", narration=RANI.replace("98-", "99-")), both, "manual")
    conn.commit()
    yield conn
    conn.close()


def payee_names(db: sqlite3.Connection) -> set[str]:
    return {r[0] for r in db.execute('SELECT p.name FROM "transaction" t JOIN party p ON p.id = t.party_id')}


def test_a_dry_run_reports_and_writes_nothing(db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]) -> None:
    assert repair_cut_upi_ids.main(["--dry-run"]) == 0
    assert "2 rows would be moved off a cut UPI ID" in capsys.readouterr().out
    assert db.execute("SELECT count(*) FROM party_alias WHERE value = '2@axl'").fetchone()[0] == 1
    assert payee_names(db) == {"Asha Test"}


def test_each_person_gets_their_own_payee_by_the_whole_id(db: sqlite3.Connection,
                                                           capsys: pytest.CaptureFixture[str]) -> None:
    assert repair_cut_upi_ids.main([]) == 0
    assert "2 rows moved off a cut UPI ID; 1 payees made; 1 aliases removed." in capsys.readouterr().out
    vpas = {r[0] for r in db.execute("SELECT value FROM party_alias WHERE kind = 'vpa'")}
    assert vpas == {"9000000001-2@axl", "9000000002-2@axl"}


def test_a_row_chosen_by_hand_keeps_its_payee(db: sqlite3.Connection) -> None:
    repair_cut_upi_ids.main([])
    row = db.execute('SELECT p.name FROM "transaction" t JOIN party p ON p.id = t.party_id'
                     " WHERE t.party_source = 'manual'").fetchone()
    assert row[0] == "Asha Test"


def test_the_second_person_is_a_payee_of_their_own(db: sqlite3.Connection) -> None:
    repair_cut_upi_ids.main([])
    rani = db.execute('SELECT p.name FROM "transaction" t JOIN party p ON p.id = t.party_id'
                      " WHERE t.narration = ? AND t.party_source = 'auto'", (RANI,)).fetchone()
    assert rani[0] == "Rani Test"


def test_a_person_linked_through_the_old_payee_is_unlinked_with_it(db: sqlite3.Connection) -> None:
    both = db.execute("SELECT party_id FROM party_alias WHERE value = '2@axl'").fetchone()[0]
    db.execute("UPDATE party SET kind = 'person' WHERE id = ?", (both,))
    db.execute("UPDATE \"transaction\" SET person_id = ?, person_source = 'link' WHERE party_source = 'auto'",
               (both,))
    db.commit()
    repair_cut_upi_ids.main([])
    rani = db.execute('SELECT person_id, person_source FROM "transaction" WHERE narration = ?', (RANI,)).fetchone()
    assert tuple(rani) == (None, None)


def test_a_second_run_changes_nothing(db: sqlite3.Connection, capsys: pytest.CaptureFixture[str]) -> None:
    repair_cut_upi_ids.main([])
    capsys.readouterr()
    assert repair_cut_upi_ids.main([]) == 0
    assert "0 rows moved off a cut UPI ID; 0 payees made; 0 aliases removed." in capsys.readouterr().out


def test_a_cut_id_added_by_hand_is_left_and_reported(db: sqlite3.Connection,
                                                      capsys: pytest.CaptureFixture[str]) -> None:
    db.execute("UPDATE party_alias SET source = 'manual' WHERE value = '2@axl'")
    db.commit()
    assert repair_cut_upi_ids.main([]) == 0
    out = capsys.readouterr().out
    assert "0 rows moved" in out and "1 added by hand were left" in out
    assert db.execute("SELECT count(*) FROM party_alias WHERE value = '2@axl'").fetchone()[0] == 1


def test_a_missing_database_is_reported_not_created(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    missing = tmp_path / "none.db"
    assert repair_cut_upi_ids.main(["--db", str(missing)]) == 1
    assert "No database" in capsys.readouterr().out and not missing.exists()
