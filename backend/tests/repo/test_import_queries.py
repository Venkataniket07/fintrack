"""repo.transactions read queries the preview uses: rows already stored, and earlier imports of a file."""

import sqlite3

from app.repo import transactions
from tests.repo.test_transactions_repo import STATEMENT, account, imp, row


def test_count_existing_is_zero_on_an_empty_account(db: sqlite3.Connection) -> None:
    a = account(db)
    assert transactions.count_existing(db, a, STATEMENT) == 0


def test_count_existing_counts_rows_the_account_has(db: sqlite3.Connection) -> None:
    a = account(db)
    transactions.insert_import(db, imp(a), STATEMENT[:2])
    assert transactions.count_existing(db, a, STATEMENT) == 2


def test_count_existing_is_per_account(db: sqlite3.Connection) -> None:
    a, b = account(db), account(db, "Test Savings Two")
    transactions.insert_import(db, imp(a), STATEMENT)
    assert transactions.count_existing(db, b, STATEMENT) == 0


def test_count_existing_keeps_repeated_identical_rows_apart(db: sqlite3.Connection) -> None:
    a = account(db)
    twice = [row(), row()]  # same date, amount and balance: numbered 0 and 1, both stored
    transactions.insert_import(db, imp(a), twice[:1])
    assert transactions.count_existing(db, a, twice) == 1
    transactions.insert_import(db, imp(a), twice)
    assert transactions.count_existing(db, a, twice) == 2


def test_count_existing_matches_what_a_reimport_stores(db: sqlite3.Connection) -> None:
    a = account(db)
    many = [row(f"2026-01-{1 + i % 28:02d}", amount=100 + i, balance=1_000_000 + i) for i in range(1200)]
    many.sort(key=lambda r: r.txn_date)
    first = transactions.insert_import(db, imp(a), many[:700])  # more rows than one query chunk
    assert first.rows_new == 700
    expected = transactions.insert_import(db, imp(a, seed="b"), many)
    assert expected.rows_duplicate == 700
    assert transactions.count_existing(db, a, many) == 1200  # now all stored


def test_count_existing_of_no_rows(db: sqlite3.Connection) -> None:
    assert transactions.count_existing(db, account(db), []) == 0


def test_active_imports_with_hash_newest_first(db: sqlite3.Connection) -> None:
    a = account(db)
    first = transactions.insert_import(db, imp(a, seed="same"), STATEMENT)
    transactions.insert_import(db, imp(a, seed="other"), STATEMENT)
    second = transactions.insert_import(db, imp(a, seed="same"), STATEMENT)
    found = transactions.active_imports_with_hash(db, imp(a, seed="same").file_hash)
    assert [f.id for f in found] == [second.import_id, first.import_id]
    assert all(f.account_id == a and f.created_at.endswith("+00:00") for f in found)


def test_active_imports_with_hash_skips_undone_and_unknown(db: sqlite3.Connection) -> None:
    a = account(db)
    res = transactions.insert_import(db, imp(a, seed="x"), STATEMENT)
    db.execute("DELETE FROM import_transaction WHERE import_id = ?", (res.import_id,))
    db.execute("UPDATE \"import\" SET status = 'undone', undone_at = '2026-01-09T00:00:00+00:00' WHERE id = ?",
               (res.import_id,))
    assert transactions.active_imports_with_hash(db, imp(a, seed="x").file_hash) == []
    assert transactions.active_imports_with_hash(db, "0" * 64) == []
