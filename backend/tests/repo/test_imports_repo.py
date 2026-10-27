"""repo.imports: the import history, and the figures coverage is built from (task 5.6). Invented data."""

import hashlib
import sqlite3
from dataclasses import replace

from app.repo import imports, transactions
from tests.repo.conftest import NOW
from tests.repo.test_transactions_repo import account, imp, row


def make(db: sqlite3.Connection, acc: int, seed: str = "a", rows: list[transactions.NewTxn] | None = None,
         period: tuple[str, str] | None = None, file_size: int | None = None,
         footer: tuple[int, int] | None = None) -> int:
    base = replace(imp(acc, seed=seed), file_size=file_size)
    if period:
        base = replace(base, period_from=period[0], period_to=period[1])
    if footer:
        base = replace(base, footer_opening_paise=footer[0], footer_closing_paise=footer[1])
    return transactions.insert_import(db, base, rows or [row()]).import_id


def test_history_is_newest_first_with_the_account_name(db: sqlite3.Connection) -> None:
    a = account(db, "Test Savings")
    first, second = make(db, a, "a"), make(db, a, "b")
    got = imports.list_imports(db)
    assert [i.id for i in got] == [second, first] and got[0].account_name == "Test Savings"
    assert (got[0].file_name, got[0].file_type, got[0].bank, got[0].status) == ("statement.xlsx", "xlsx", "hdfc", "active")
    assert (got[1].rows_new, got[1].rows_duplicate, got[0].rows_new, got[0].rows_duplicate) == (1, 0, 0, 1)  # same row twice
    assert (got[0].balance_check, got[0].balance_breaks, got[0].breaks_accepted) == ("not_run", 0, False)


def test_history_carries_period_size_and_stored_state(db: sqlite3.Connection) -> None:
    a = account(db)
    i = make(db, a, period=("2026-01-01", "2026-01-31"), file_size=99)
    got = imports.get_import(db, i)
    assert got is not None
    assert (got.period_from, got.period_to, got.file_size, got.file_deleted_at) == ("2026-01-01", "2026-01-31", 99, None)


def test_an_import_made_before_files_were_kept_has_no_size(db: sqlite3.Connection) -> None:
    got = imports.get_import(db, make(db, account(db)))
    assert got is not None and got.file_size is None and got.period_from is None


def test_history_is_empty_when_nothing_was_imported(db: sqlite3.Connection) -> None:
    assert imports.list_imports(db) == [] and imports.get_import(db, 1) is None


def test_an_undone_import_stays_in_the_history(db: sqlite3.Connection) -> None:
    i = make(db, account(db))
    db.execute('UPDATE "import" SET status = \'undone\', undone_at = ? WHERE id = ?', (NOW, i))
    got = imports.get_import(db, i)
    assert got is not None and got.status == "undone"


# --- marking the stored file deleted ---

def test_marking_deleted_covers_every_import_with_that_hash(db: sqlite3.Connection) -> None:
    a = account(db)
    one, two = make(db, a, "same", file_size=10), make(db, a, "same", file_size=10)
    other = make(db, a, "other", file_size=10)
    assert imports.mark_file_deleted(db, hashlib.sha256(b"same").hexdigest()) == 2
    gone = {i.id for i in imports.list_imports(db) if i.file_deleted_at}
    assert gone == {one, two} and other not in gone


def test_marking_deleted_skips_imports_that_never_had_a_file(db: sqlite3.Connection) -> None:
    a = account(db)
    make(db, a, "same")  # no file_size: made before files were kept
    assert imports.mark_file_deleted(db, hashlib.sha256(b"same").hexdigest()) == 0


def test_marking_deleted_twice_changes_nothing_the_second_time(db: sqlite3.Connection) -> None:
    make(db, account(db), "same", file_size=10)
    h = hashlib.sha256(b"same").hexdigest()
    imports.mark_file_deleted(db, h)
    stamp = [i.file_deleted_at for i in imports.list_imports(db)]
    assert imports.mark_file_deleted(db, h) == 0 and [i.file_deleted_at for i in imports.list_imports(db)] == stamp


def test_marking_deleted_leaves_the_rows(db: sqlite3.Connection) -> None:
    a = account(db)
    make(db, a, "same", rows=[row(), row("2026-01-06", amount=500, balance=89500)], file_size=10)
    imports.mark_file_deleted(db, hashlib.sha256(b"same").hexdigest())
    assert len(transactions.list_transactions(db, a)) == 2


# --- what coverage is built from ---

def stmt(db: sqlite3.Connection, acc: int, seed: str, start: str, end: str, rows: list[transactions.NewTxn],
         footer: tuple[int, int] | None = None) -> int:
    return make(db, acc, seed, rows, period=(start, end), footer=footer)


def test_only_active_imports_with_a_period_count(db: sqlite3.Connection) -> None:
    a = account(db)
    live = stmt(db, a, "a", "2026-01-01", "2026-01-31", [row()])
    undone = stmt(db, a, "b", "2026-02-01", "2026-02-28", [row("2026-02-05", amount=100, balance=1)])
    db.execute('UPDATE "import" SET status = \'undone\', undone_at = ? WHERE id = ?', (NOW, undone))
    make(db, a, "c")  # no period
    assert [s.import_id for s in imports.coverage_inputs(db)] == [live]


def test_the_footer_figures_are_used_when_the_bank_printed_them(db: sqlite3.Connection) -> None:
    a = account(db)
    stmt(db, a, "a", "2026-01-01", "2026-01-31", [row()], footer=(111, 222))
    s = imports.coverage_inputs(db)[0]
    assert (s.account_id, s.opening_paise, s.closing_paise) == (a, 111, 222)


def test_without_a_footer_the_figures_come_from_the_first_and_last_row(db: sqlite3.Connection) -> None:
    a = account(db)
    rows = [row("2026-01-05", "debit", 10_000, 90_000), row("2026-01-06", "credit", 50_000, 140_000, "NEFT-TEST ONE"),
            row("2026-01-07", "debit", 2_500, 137_500, "UPI-TEST TWO")]
    stmt(db, a, "a", "2026-01-01", "2026-01-31", rows)
    s = imports.coverage_inputs(db)[0]
    assert (s.opening_paise, s.closing_paise) == (100_000, 137_500)  # before the first debit; after the last row


def test_rows_on_one_date_are_ended_by_their_order_in_the_file(db: sqlite3.Connection) -> None:
    a = account(db)
    rows = [row("2026-01-05", "debit", 10_000, 90_000), row("2026-01-05", "credit", 5_000, 95_000, "NEFT-TEST ONE"),
            row("2026-01-05", "debit", 1_000, 94_000, "UPI-TEST TWO")]
    stmt(db, a, "a", "2026-01-01", "2026-01-31", rows)
    s = imports.coverage_inputs(db)[0]
    assert (s.opening_paise, s.closing_paise) == (100_000, 94_000)  # first and last of the day, not the lowest balance


def test_a_credit_first_row_gives_the_opening_balance(db: sqlite3.Connection) -> None:
    a = account(db)
    stmt(db, a, "a", "2026-01-01", "2026-01-31", [row("2026-01-05", "credit", 30_000, 130_000)])
    assert imports.coverage_inputs(db)[0].opening_paise == 100_000


def test_a_statement_without_running_balances_has_no_figures(db: sqlite3.Connection) -> None:
    a = account(db)
    stmt(db, a, "a", "2026-01-01", "2026-01-31", [row(balance=None)])
    s = imports.coverage_inputs(db)[0]
    assert (s.opening_paise, s.closing_paise) == (None, None)


def test_figures_are_per_import_even_when_rows_are_shared(db: sqlite3.Connection) -> None:
    a = account(db)
    jan = [row("2026-01-05", "debit", 10_000, 90_000)]
    feb = [row("2026-02-05", "debit", 5_000, 85_000, "UPI-TEST TWO")]
    stmt(db, a, "a", "2026-01-01", "2026-01-31", jan)
    stmt(db, a, "b", "2026-01-01", "2026-02-28", jan + feb)  # re-states January's row
    first, second = imports.coverage_inputs(db)
    assert (first.opening_paise, first.closing_paise) == (100_000, 90_000)
    assert (second.opening_paise, second.closing_paise) == (100_000, 85_000)


def test_imports_of_two_accounts_are_kept_apart(db: sqlite3.Connection) -> None:
    a, b = account(db), account(db, "Test Savings Two")
    stmt(db, a, "a", "2026-01-01", "2026-01-31", [row()])
    stmt(db, b, "b", "2026-03-01", "2026-03-31", [row("2026-03-05")])
    assert sorted(s.account_id for s in imports.coverage_inputs(db)) == [a, b]
