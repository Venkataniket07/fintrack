"""What an import now records (task 5.5): period, size, accepted breaks, row flags and categories, and one
transaction around several repo calls. All data is invented."""

import sqlite3
from dataclasses import replace

import pytest

from app.repo import accounts, transactions
from app.repo.db import transaction
from app.repo.transactions import NewTxn
from tests.repo.conftest import count
from tests.repo.test_transactions_repo import STATEMENT, account, imp


def test_the_import_records_period_size_and_accepted_breaks(db: sqlite3.Connection) -> None:
    a = account(db)
    base = imp(a)
    res = transactions.insert_import(db, replace(
        base, file_size=1234, period_from="2026-01-01", period_to="2026-01-31", balance_check="fail",
        balance_breaks=2, breaks_accepted=True), STATEMENT)
    assert db.execute('SELECT file_size, period_from, period_to, breaks_accepted FROM "import" WHERE id = ?',
                      (res.import_id,)).fetchone() == (1234, "2026-01-01", "2026-01-31", 1)


def test_the_new_import_fields_default_to_unknown(db: sqlite3.Connection) -> None:
    res = transactions.insert_import(db, imp(account(db)), STATEMENT)
    assert db.execute('SELECT file_size, period_from, period_to, breaks_accepted FROM "import" WHERE id = ?',
                      (res.import_id,)).fetchone() == (None, None, None, 0)


def test_accepting_breaks_needs_a_failed_check(db: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        transactions.insert_import(db, replace(imp(account(db)), breaks_accepted=True), STATEMENT)
    assert count(db, "import") == 0 and count(db, "transaction") == 0


def test_row_flags_are_stored_comma_separated(db: sqlite3.Connection) -> None:
    a = account(db)
    rows = [replace(STATEMENT[0], flags=("balance-break", "long-narration")), replace(STATEMENT[1], flags=())]
    transactions.insert_import(db, imp(a), rows)
    assert [r[0] for r in db.execute('SELECT flags FROM "transaction" ORDER BY id')] == ["balance-break,long-narration", None]


def test_an_unknown_flag_is_refused_before_anything_is_written(db: sqlite3.Connection) -> None:
    rows = [replace(STATEMENT[0], flags=("nonsense",))]
    with pytest.raises(ValueError):
        transactions.insert_import(db, imp(account(db)), rows)
    assert count(db, "import") == 0 and count(db, "transaction") == 0


def test_channel_and_category_are_stored_with_the_row(db: sqlite3.Connection) -> None:
    a = account(db)
    rows = [replace(STATEMENT[0], channel="UPI", category_key="food", category_source="rule"), STATEMENT[1]]
    transactions.insert_import(db, imp(a), rows)
    assert db.execute('SELECT channel, category_key, category_source FROM "transaction" ORDER BY id').fetchall() == [
        ("UPI", "food", "rule"), (None, None, "none")]


def test_a_category_source_without_a_key_is_refused(db: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        transactions.insert_import(db, imp(account(db)), [replace(STATEMENT[0], category_source="rule")])
    assert count(db, "import") == 0


def test_a_duplicate_row_keeps_the_stored_flags_and_category(db: sqlite3.Connection) -> None:
    a = account(db)
    transactions.insert_import(db, imp(a), [replace(STATEMENT[0], category_key="food", category_source="rule")])
    transactions.insert_import(db, imp(a), [STATEMENT[0]])  # the same row again, with nothing
    assert db.execute('SELECT category_key, category_source FROM "transaction"').fetchall() == [("food", "rule")]


def test_a_transaction_wraps_several_calls_and_commits_them_together(db: sqlite3.Connection) -> None:
    with transaction(db):
        a = account(db)
        transactions.insert_import(db, imp(a), STATEMENT)  # opens its own transaction inside ours
        assert db.in_transaction
    assert not db.in_transaction and count(db, "import") == 1 and count(db, "transaction") == len(STATEMENT)


def test_a_failure_anywhere_rolls_everything_back(db: sqlite3.Connection) -> None:
    before = (count(db, "account"), count(db, "import"), count(db, "transaction"))
    with pytest.raises(RuntimeError):
        with transaction(db):
            a = account(db)
            transactions.insert_import(db, imp(a), STATEMENT)
            raise RuntimeError("after the import")
    assert (count(db, "account"), count(db, "import"), count(db, "transaction")) == before
    assert not db.in_transaction


def test_a_failed_inner_call_inside_a_transaction_rolls_the_whole_thing_back(db: sqlite3.Connection) -> None:
    before = count(db, "account")
    with pytest.raises(sqlite3.IntegrityError):
        with transaction(db):
            a = account(db)
            transactions.insert_import(db, replace(imp(a), breaks_accepted=True), STATEMENT)
    assert count(db, "account") == before and not db.in_transaction


def test_the_inner_call_alone_is_still_its_own_transaction(db: sqlite3.Connection) -> None:
    a = account(db)
    transactions.insert_import(db, imp(a), STATEMENT)
    assert not db.in_transaction and count(db, "import") == 1


def test_snapshots_written_in_the_same_transaction_roll_back_too(db: sqlite3.Connection) -> None:
    a = account(db)
    with pytest.raises(RuntimeError):
        with transaction(db):
            res = transactions.insert_import(db, imp(a), STATEMENT)
            accounts.add_snapshot(db, a, "2026-01-31", 100, "statement_footer", res.import_id)
            raise RuntimeError("late")
    assert count(db, "account_snapshot") == 0 and count(db, "import") == 0


def test_newtxn_defaults_are_unchanged() -> None:
    t = NewTxn("2026-01-01", "debit", 100, 900, "X", None)
    assert (t.flags, t.channel, t.category_key, t.category_source) == ((), None, None, "none")
