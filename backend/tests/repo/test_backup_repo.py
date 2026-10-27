"""Reading everything for a backup or an export (task 13.1): rows with their names, the database copy,
and the stored-file list. All data is invented."""

import sqlite3
from pathlib import Path

import pytest

from app.repo import accounts, backup, parties, transactions, transfers
from app.repo.transactions import NewImport, NewTxn
from app.repo.transfers import NewLink
from tests.repo.conftest import self_id


def account(db: sqlite3.Connection, name: str, kind: str = "savings") -> int:
    return accounts.create_account(db, self_id(db), kind, name, "HDFC" if kind != "cash" else None).id


def imp(db: sqlite3.Connection, acc: int, rows: list[NewTxn], seed: str = "a") -> int:
    new = NewImport(acc, "hdfc", "detected", 90, f"{seed}.xlsx", (seed * 64)[:64], "xlsx")
    return transactions.insert_import(db, new, rows).import_id


def row_ids(db: sqlite3.Connection) -> dict[str, int]:
    return {n: i for i, n in db.execute('SELECT id, narration FROM "transaction"')}


def test_an_empty_database_exports_no_rows(db: sqlite3.Connection) -> None:
    assert list(backup.export_rows(db)) == []


def test_rows_come_with_their_account_and_party_by_account_then_date(db: sqlite3.Connection) -> None:
    a, b = account(db, "Test Savings"), account(db, "Test Current", "current")
    imp(db, b, [NewTxn("2026-02-01", "credit", 5_000, 5_000, "NEFT-TEST SALARY", "R1", channel="NEFT")], "b")
    imp(db, a, [NewTxn("2026-01-05", "debit", 100, 99_900, "UPI-TEST TEA", None),
                NewTxn("2026-01-09", "debit", 12_345, 87_555, "UPI-TEST SHOP", None,
                       flags=("balance-break", "long-narration"), channel="UPI",
                       category_key="groceries", category_source="rule")], "a")
    shop = parties.create_party(db, "merchant", "Test Shop")
    transactions.set_manual_party(db, row_ids(db)["UPI-TEST SHOP"], shop.id)
    transactions.set_note(db, row_ids(db)["UPI-TEST SHOP"], "weekly shop")

    rows = list(backup.export_rows(db))

    assert [(r.account, r.txn_date) for r in rows] == [("Test Savings", "2026-01-05"), ("Test Savings", "2026-01-09"),
                                                       ("Test Current", "2026-02-01")]
    shop_row = rows[1]
    assert (shop_row.direction, shop_row.amount_paise, shop_row.balance_paise) == ("debit", 12_345, 87_555)
    assert (shop_row.narration, shop_row.ref_no, shop_row.channel) == ("UPI-TEST SHOP", None, "UPI")
    assert (shop_row.category_key, shop_row.category_source) == ("groceries", "rule")
    assert (shop_row.party, shop_row.note, shop_row.flags) == ("Test Shop", "weekly shop", ("balance-break", "long-narration"))
    assert rows[0].party is None and rows[0].flags == () and rows[0].category_key is None
    assert rows[2].ref_no == "R1"


def test_a_row_without_a_balance_exports_none(db: sqlite3.Connection) -> None:
    imp(db, account(db, "Test Savings"), [NewTxn("2026-01-05", "debit", 100, None, "UPI-TEST ONE", None)])
    assert [r.balance_paise for r in backup.export_rows(db)] == [None]


def test_the_transfer_column_follows_the_live_link_only(db: sqlite3.Connection) -> None:
    a, b = account(db, "Test Savings"), account(db, "Test Current", "current")
    imp(db, a, [NewTxn("2026-01-05", "debit", 1_000, 9_000, "OUT ONE", None),
                NewTxn("2026-01-06", "debit", 2_000, 7_000, "OUT TWO", None),
                NewTxn("2026-01-07", "debit", 3_000, 4_000, "OUT THREE", None)], "a")
    imp(db, b, [NewTxn("2026-01-05", "credit", 1_000, 1_000, "IN ONE", None),
                NewTxn("2026-01-06", "credit", 2_000, 3_000, "IN TWO", None)], "b")
    ids = row_ids(db)
    transfers.insert_links(db, [NewLink(1_000, a, ids["OUT ONE"], b, ids["IN ONE"], "confirmed", "manual", None),
                                NewLink(2_000, a, ids["OUT TWO"], b, ids["IN TWO"], "rejected", "matcher", 60),
                                NewLink(3_000, a, ids["OUT THREE"], b, None, "suggested", "matcher", 70)])

    marks = {r.narration: r.transfer for r in backup.export_rows(db)}

    assert marks == {"OUT ONE": "confirmed", "IN ONE": "confirmed", "OUT TWO": None, "IN TWO": None,
                     "OUT THREE": "suggested"}


# --- the database copy ---

def test_the_copy_holds_every_row_and_passes_the_integrity_check(db: sqlite3.Connection, tmp_path: Path) -> None:
    imp(db, account(db, "Test Savings"), [NewTxn("2026-01-05", "debit", 100, 900, "UPI-TEST ONE", None)])
    dest = tmp_path / "copy.db"

    backup.copy_database(db, dest)

    copy = sqlite3.connect(dest)
    try:
        assert copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert copy.execute('SELECT narration, amount_paise FROM "transaction"').fetchall() == [("UPI-TEST ONE", 100)]
        assert copy.execute("SELECT name FROM account").fetchall() == [("Test Savings",)]
        assert copy.execute("PRAGMA user_version").fetchone()[0] == backup.schema_version(db)
    finally:
        copy.close()


def test_the_copy_is_one_file(db: sqlite3.Connection, tmp_path: Path) -> None:
    db.execute("INSERT INTO party (kind, name) VALUES ('person', 'Test Person')")  # the source is in WAL mode
    backup.copy_database(db, tmp_path / "copy.db")
    assert sorted(p.name for p in tmp_path.glob("copy.db*")) == ["copy.db"]


def test_a_change_after_the_copy_is_not_in_it(db: sqlite3.Connection, tmp_path: Path) -> None:
    backup.copy_database(db, tmp_path / "copy.db")
    db.execute("INSERT INTO party (kind, name) VALUES ('person', 'Test Later')")
    copy = sqlite3.connect(tmp_path / "copy.db")
    try:
        assert copy.execute("SELECT count(*) FROM party WHERE name = 'Test Later'").fetchone()[0] == 0
    finally:
        copy.close()


def test_an_existing_file_is_never_overwritten(db: sqlite3.Connection, tmp_path: Path) -> None:
    dest = tmp_path / "copy.db"
    dest.write_bytes(b"keep me")
    with pytest.raises(FileExistsError):
        backup.copy_database(db, dest)
    assert dest.read_bytes() == b"keep me"


# --- which files the database expects ---

def test_stored_hashes_are_the_files_not_deleted_by_the_user(db: sqlite3.Connection) -> None:
    a = account(db, "Test Savings")
    imp(db, a, [NewTxn("2026-01-05", "debit", 100, 900, "ONE", None)], "a")
    imp(db, a, [NewTxn("2026-01-06", "debit", 100, 800, "TWO", None)], "b")
    imp(db, a, [NewTxn("2026-01-07", "debit", 100, 700, "THREE", None)], "c")
    when = "2026-02-01T00:00:00+00:00"
    db.execute('UPDATE "import" SET file_deleted_at = ? WHERE file_name = ?', (when, "c.xlsx"))
    db.execute("UPDATE \"import\" SET status = 'undone', undone_at = ? WHERE file_name = 'b.xlsx'", (when,))

    assert backup.stored_hashes(db) == ["a" * 64, "b" * 64]  # an undone import keeps its file


# --- the JSON export's building blocks ---

def test_a_new_database_is_blank_until_it_holds_data(db: sqlite3.Connection) -> None:
    assert backup.is_blank(db)
    parties.create_party(db, "person", "Test Person")
    assert not backup.is_blank(db)


def test_columns_are_read_from_the_database_and_only_for_exported_tables(db: sqlite3.Connection) -> None:
    assert backup.table_columns(db, "party") == ["id", "kind", "name"]
    assert {"note", "party_source"} <= set(backup.table_columns(db, "transaction"))  # added by migration 002
    with pytest.raises(ValueError, match="not an exported table"):
        backup.table_columns(db, "app_auth")
    with pytest.raises(ValueError, match="not an exported table"):
        backup.table_columns(db, 'party"; DROP TABLE party; --')


def test_foreign_key_problems_name_the_row_and_its_missing_parent(db: sqlite3.Connection) -> None:
    assert backup.foreign_key_problems(db) == []
    db.execute("PRAGMA foreign_keys = OFF")
    db.execute("INSERT INTO party_alias (party_id, kind, value, source) VALUES (99, 'name', 'test one', 'auto')")
    assert backup.foreign_key_problems(db) == ["party_alias row 1 points to a missing row in party"]
