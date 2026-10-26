"""The recurring detector as a service: suggesting, re-running, and leaving the user's decisions alone (task 11.1).
Invented data."""

import logging
import sqlite3

import pytest

from app.repo import recurring as repo
from app.services import counterparties, imports
from app.services import recurring as service
from tests.repo.conftest import NOW, add_account, add_link, add_party, add_txn, count, self_id

DAYS = ("2026-01-05", "2026-02-05", "2026-03-05", "2026-04-05")


def emi(db: sqlite3.Connection, account: int, party: int, days: tuple[str, ...] = DAYS, amount: int = 1_500_000,
        direction: str = "debit") -> list[int]:
    """Rows of one payment, each with the party set."""
    ids = [add_txn(db, account, direction, amount, d, narration=f"NACH-TEST LOAN {d}") for d in days]
    db.executemany('UPDATE "transaction" SET party_id = ? WHERE id = ?', [(party, i) for i in ids])
    return ids


def series(db: sqlite3.Connection) -> list[tuple[str, str, int | None, int, str]]:
    return [(r[0], r[1], r[2], r[3], r[4]) for r in db.execute(
        "SELECT status, cadence, due_day, expected_amount_paise, direction FROM recurring_series ORDER BY id")]


def occurrences(db: sqlite3.Connection, series_id: int) -> list[int]:
    return [r[0] for r in db.execute(
        "SELECT transaction_id FROM recurring_series_txn WHERE series_id = ? ORDER BY transaction_id", (series_id,))]


def decide(db: sqlite3.Connection, status: str) -> None:
    db.execute("UPDATE recurring_series SET status = ?, decided_at = ?", (status, NOW))


# --- suggesting ---

def test_an_emi_is_suggested_with_its_rows_and_never_confirmed(db: sqlite3.Connection) -> None:
    acct, loan = add_account(db), add_party(db, "Test Loan Company")
    ids = emi(db, acct, loan)
    assert service.run_detector(db) == repo.Saved(1, 0, 0)
    assert series(db) == [("suggested", "monthly", 5, 1_500_000, "debit")]
    (row,) = db.execute("SELECT id, decided_at FROM recurring_series").fetchall()
    assert row[1] is None and occurrences(db, row[0]) == ids


def test_a_rerun_keeps_the_suggestion_and_its_id(db: sqlite3.Connection) -> None:
    acct, loan = add_account(db), add_party(db, "Test Loan Company")
    emi(db, acct, loan)
    service.run_detector(db)
    before = db.execute("SELECT id FROM recurring_series").fetchall()
    assert service.run_detector(db) == repo.Saved(0, 1, 0)
    assert db.execute("SELECT id FROM recurring_series").fetchall() == before and count(db, "recurring_series_txn") == 4


def test_a_new_row_joins_the_suggestion(db: sqlite3.Connection) -> None:
    acct, loan = add_account(db), add_party(db, "Test Loan Company")
    emi(db, acct, loan)
    service.run_detector(db)
    (new,) = emi(db, acct, loan, ("2026-05-05",))
    service.run_detector(db)
    (sid,) = (r[0] for r in db.execute("SELECT id FROM recurring_series"))
    assert new in occurrences(db, sid) and len(occurrences(db, sid)) == 5


def test_a_suggestion_the_rows_no_longer_support_is_removed(db: sqlite3.Connection) -> None:
    acct, loan = add_account(db), add_party(db, "Test Loan Company")
    ids = emi(db, acct, loan)
    service.run_detector(db)
    db.execute('DELETE FROM "transaction" WHERE id IN (?, ?)', (ids[0], ids[1]))
    assert service.run_detector(db) == repo.Saved(0, 0, 1)
    assert count(db, "recurring_series") == 0 and count(db, "recurring_series_txn") == 0


def test_rows_with_no_party_are_not_read(db: sqlite3.Connection) -> None:
    acct = add_account(db)
    for d in DAYS:
        add_txn(db, acct, "debit", 1_500_000, d)
    assert service.run_detector(db) == repo.Saved(0, 0, 0)


def test_the_user_own_party_is_not_a_series(db: sqlite3.Connection) -> None:
    acct = add_account(db)
    emi(db, acct, self_id(db))
    assert service.run_detector(db) == repo.Saved(0, 0, 0)


def test_rows_in_a_confirmed_transfer_are_left_out(db: sqlite3.Connection) -> None:
    sav, dep, loan = add_account(db), add_account(db, "deposit", "Test Deposit"), add_party(db, "Test Sip House")
    ids = emi(db, sav, loan)
    for i in ids[:2]:
        add_link(db, sav, dep, 1_500_000, debit_txn=i, status="confirmed")
    assert service.run_detector(db) == repo.Saved(0, 0, 0)  # two rows left: below the minimum


def test_a_suggested_transfer_does_not_hide_a_row(db: sqlite3.Connection) -> None:
    sav, dep, loan = add_account(db), add_account(db, "deposit", "Test Deposit"), add_party(db, "Test Sip House")
    ids = emi(db, sav, loan)
    add_link(db, sav, dep, 1_500_000, debit_txn=ids[0], status="suggested")
    assert service.run_detector(db).added == 1


def test_a_credit_series_is_suggested_with_no_due_day(db: sqlite3.Connection) -> None:
    acct, payer = add_account(db), add_party(db, "Test Payer")
    emi(db, acct, payer, ("2026-01-01", "2026-02-01", "2026-03-01"), 5_000_000, "credit")
    service.run_detector(db)
    assert series(db) == [("suggested", "monthly", None, 5_000_000, "credit")]


# --- the user's decisions stand ---

@pytest.mark.parametrize("status", ["confirmed", "dismissed"])
def test_a_decided_series_is_not_suggested_again(db: sqlite3.Connection, status: str) -> None:
    acct, loan = add_account(db), add_party(db, "Test Loan Company")
    emi(db, acct, loan)
    service.run_detector(db)
    decide(db, status)
    assert service.run_detector(db) == repo.Saved(0, 0, 0)
    assert series(db) == [(status, "monthly", 5, 1_500_000, "debit")]


def test_a_dismissed_series_stays_dismissed_when_rows_arrive(db: sqlite3.Connection) -> None:
    acct, loan = add_account(db), add_party(db, "Test Loan Company")
    emi(db, acct, loan)
    service.run_detector(db)
    decide(db, "dismissed")
    emi(db, acct, loan, ("2026-05-05", "2026-06-05"))
    service.run_detector(db)
    assert [s[0] for s in series(db)] == ["dismissed"]


def test_another_amount_to_the_same_party_is_still_suggested(db: sqlite3.Connection) -> None:
    acct, loan = add_account(db), add_party(db, "Test Loan Company")
    emi(db, acct, loan)
    service.run_detector(db)
    decide(db, "dismissed")
    emi(db, acct, loan, DAYS, 99_900)
    service.run_detector(db)
    assert [(s[0], s[3]) for s in series(db)] == [("dismissed", 1_500_000), ("suggested", 99_900)]


def test_a_decision_is_not_touched_while_suggestions_refresh(db: sqlite3.Connection) -> None:
    acct, loan, other = add_account(db), add_party(db, "Test Loan Company"), add_party(db, "Test Gym")
    emi(db, acct, loan)
    service.run_detector(db)
    decide(db, "confirmed")
    emi(db, acct, other, DAYS, 70_000)
    service.run_detector(db)
    assert [s[0] for s in series(db)] == ["confirmed", "suggested"]


# --- hooks ---

def test_the_detector_hooks_run_after_the_counterparty_hook() -> None:
    hooks = imports.POST_IMPORT_HOOKS
    assert hooks.index(counterparties.after_import) < hooks.index(service.after_import)
    assert service.after_undo in imports.POST_UNDO_HOOKS


def test_a_failure_in_the_hook_is_logged_and_does_not_raise(db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch,
                                                            caplog: pytest.LogCaptureFixture) -> None:
    def boom(conn: sqlite3.Connection) -> repo.Saved:
        raise RuntimeError("test failure")
    monkeypatch.setattr(service, "run_detector", boom)
    with caplog.at_level(logging.ERROR):
        service.after_import(db, 1)
    assert "recurring detector failed" in caplog.text
