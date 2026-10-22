"""schema.sql: the import and transaction columns added when the schema was frozen (task 5.1)."""

import sqlite3

import pytest

from tests.repo.conftest import add_account, add_import, add_txn

FAIL = "balance_check = 'fail', balance_breaks = 2"


@pytest.fixture
def imp(db: sqlite3.Connection) -> int:
    return add_import(db, add_account(db))


def update(db: sqlite3.Connection, imp: int, assignment: str) -> None:
    db.execute(f'UPDATE "import" SET {assignment} WHERE id = ?', (imp,))


def refused(db: sqlite3.Connection, imp: int, assignment: str) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="CHECK|NOT NULL"):
        update(db, imp, assignment)


def test_new_columns_default_to_unset(db: sqlite3.Connection, imp: int) -> None:
    row = db.execute(
        'SELECT file_size, file_deleted_at, period_from, period_to, breaks_accepted FROM "import" WHERE id = ?',
        (imp,),
    ).fetchone()
    assert row == (None, None, None, None, 0)


# --- file_size, file_deleted_at ---

def test_file_size_is_a_whole_number_of_bytes(db: sqlite3.Connection, imp: int) -> None:
    update(db, imp, "file_size = 48213")
    update(db, imp, "file_size = 0")
    for bad in ("-1", "12.5", "'twelve'"):
        refused(db, imp, f"file_size = {bad}")


def test_file_deleted_at_is_a_timestamp(db: sqlite3.Connection, imp: int) -> None:
    update(db, imp, "file_deleted_at = '2026-01-05T10:00:00+00:00'")
    refused(db, imp, "file_deleted_at = 'yesterday'")


# --- period ---

def test_period_is_both_dates_or_neither_and_in_order(db: sqlite3.Connection, imp: int) -> None:
    update(db, imp, "period_from = '2026-01-01', period_to = '2026-01-31'")
    update(db, imp, "period_from = '2026-01-31', period_to = '2026-01-31'")
    refused(db, imp, "period_from = '2026-01-01', period_to = NULL")
    refused(db, imp, "period_from = NULL, period_to = '2026-01-31'")
    refused(db, imp, "period_from = '2026-02-01', period_to = '2026-01-31'")
    refused(db, imp, "period_from = '01/01/2026', period_to = '2026-01-31'")


# --- breaks_accepted ---

def test_breaks_are_accepted_only_on_a_failed_check(db: sqlite3.Connection, imp: int) -> None:
    refused(db, imp, "breaks_accepted = 1")  # the check passed: nothing to accept
    update(db, imp, f"{FAIL}, breaks_accepted = 1")
    update(db, imp, f"{FAIL}, breaks_accepted = 0")


def test_breaks_accepted_is_zero_or_one(db: sqlite3.Connection, imp: int) -> None:
    for bad in ("2", "-1", "NULL", "'one'", "1.5"):
        refused(db, imp, f"{FAIL}, breaks_accepted = {bad}")


# --- transaction.flags ---

def flags(db: sqlite3.Connection, txn: int, value: str | None) -> None:
    db.execute('UPDATE "transaction" SET flags = ? WHERE id = ?', (value, txn))


def test_flags_are_null_when_there_are_none(db: sqlite3.Connection) -> None:
    txn = add_txn(db, add_account(db))
    assert db.execute('SELECT flags FROM "transaction" WHERE id = ?', (txn,)).fetchone() == (None,)
    flags(db, txn, "balance-break")
    flags(db, txn, "balance-break,long-narration,header-text")
    flags(db, txn, None)


@pytest.mark.parametrize("bad", ["", ",", "balance-break,", ",balance-break", "a,,b", "balance-break, long-narration"])
def test_flags_refuse_an_empty_or_malformed_list(db: sqlite3.Connection, bad: str) -> None:
    txn = add_txn(db, add_account(db))
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        flags(db, txn, bad)
