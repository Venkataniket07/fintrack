"""The CSV export and the full backup (task 13.1): the service, then the downloads. Invented data."""

import csv
import io
import json
import re
import sqlite3
import zipfile
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config, storage
from app.categorize import active_categories
from app.money import to_paise
from app.repo import accounts, parties, transactions, transfers
from app.repo.transactions import NewImport, NewTxn
from app.repo.transfers import NewLink
from app.services import backup

BOM = "﻿"
LATER = "2026-02-01T00:00:00+00:00"


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr("tempfile.tempdir", str(scratch))  # a download must leave nothing here
    return tmp_path / "uploads"


def savings(db: sqlite3.Connection, name: str = "Test Savings") -> int:
    return accounts.create_account(db, parties.get_self_party(db).id, "savings", name, "HDFC").id


def add_import(db: sqlite3.Connection, acc: int, rows: list[NewTxn], data: bytes | None = None, seed: str = "a") -> int:
    """An import; with `data`, its original file is stored too and the record names it."""
    digest = storage.put(data).file_hash if data is not None else (seed * 64)[:64]
    imp = NewImport(acc, "hdfc", "detected", 90, f"{seed}.xlsx", digest, "xlsx")
    return transactions.insert_import(db, imp, rows).import_id


def read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    text = path.read_bytes().decode("utf-8")
    assert text.startswith(BOM)  # a spreadsheet reads UTF-8 only with it
    rows = list(csv.reader(io.StringIO(text.removeprefix(BOM), newline="")))
    return rows[0], [dict(zip(rows[0], r, strict=True)) for r in rows[1:]]


def sql_total(db: sqlite3.Connection, direction: str) -> int:
    return db.execute('SELECT COALESCE(SUM(amount_paise), 0) FROM "transaction" WHERE direction = ?', (direction,)).fetchone()[0]


def scratch_files(tmp_path: Path) -> list[Path]:
    return list((tmp_path / "scratch").iterdir())


# --- the CSV ---

def test_an_empty_database_exports_the_header_only(db: sqlite3.Connection, tmp_path: Path) -> None:
    out = tmp_path / "t.csv"
    summary = backup.write_csv(db, out)
    header, rows = read_csv(out)
    assert header == list(backup.CSV_COLUMNS) and rows == []
    assert (summary.rows, summary.debit_paise, summary.credit_paise) == (0, 0, 0)


def test_the_csv_totals_equal_the_database_totals(db: sqlite3.Connection, tmp_path: Path) -> None:
    a, b = savings(db), savings(db, "Test Current")
    add_import(db, a, [NewTxn("2026-01-05", "debit", 12_345, 87_655, "UPI-TEST ONE", None),
                       NewTxn("2026-01-06", "credit", 3_350_050, 3_437_705, "NEFT-TEST SALARY", "R1"),
                       NewTxn("2026-01-07", "debit", 1, 3_437_704, "FEE ONE PAISE", None),
                       NewTxn("2026-01-07", "debit", 1, 3_437_703, "FEE ONE PAISE", None)], seed="a")
    add_import(db, b, [NewTxn("2026-02-01", "debit", 99_999_999, None, "BIG TEST PAYMENT", None)], seed="b")
    out = tmp_path / "t.csv"

    summary = backup.write_csv(db, out)
    _, rows = read_csv(out)

    assert len(rows) == summary.rows == 5
    debits = sum(to_paise(r["Debit"]) or 0 for r in rows)
    credits = sum(to_paise(r["Credit"]) or 0 for r in rows)
    assert (debits, credits) == (sql_total(db, "debit"), sql_total(db, "credit"))
    assert (summary.debit_paise, summary.credit_paise) == (debits, credits)


def test_a_row_has_one_amount_column_filled_in_plain_rupees(db: sqlite3.Connection, tmp_path: Path) -> None:
    add_import(db, savings(db), [NewTxn("2026-01-05", "debit", 12_345, 87_655, "UPI-TEST ONE", None),
                                 NewTxn("2026-01-06", "credit", 3_350_050, -5, "NEFT-TEST SALARY", "R1")])
    out = tmp_path / "t.csv"
    backup.write_csv(db, out)
    _, rows = read_csv(out)
    assert [(r["Debit"], r["Credit"], r["Balance"]) for r in rows] == [("123.45", "", "876.55"), ("", "33500.50", "-0.05")]
    assert Decimal(rows[0]["Debit"]) * 100 == 12_345  # a plain number, no grouping


def test_a_row_without_a_balance_leaves_the_cell_empty(db: sqlite3.Connection, tmp_path: Path) -> None:
    add_import(db, savings(db), [NewTxn("2026-01-05", "debit", 100, None, "UPI-TEST ONE", None)])
    out = tmp_path / "t.csv"
    backup.write_csv(db, out)
    assert read_csv(out)[1][0]["Balance"] == ""


def test_every_column_is_filled_from_the_row(db: sqlite3.Connection, tmp_path: Path) -> None:
    a, b = savings(db), savings(db, "Test Current")
    add_import(db, a, [NewTxn("2026-01-09", "debit", 12_345, 87_655, "UPI-TEST SHOP", "REF1", flags=("balance-break",),
                              channel="UPI", category_key="groceries", category_source="rule")], seed="a")
    add_import(db, b, [NewTxn("2026-01-09", "credit", 12_345, 12_345, "IMPS-TEST IN", None)], seed="b")
    ids = {n: i for i, n in db.execute('SELECT id, narration FROM "transaction"')}
    transactions.set_manual_party(db, ids["UPI-TEST SHOP"], parties.create_party(db, "merchant", "Test Shop").id)
    transactions.set_note(db, ids["UPI-TEST SHOP"], "weekly shop")
    transfers.insert_links(db, [NewLink(12_345, a, ids["UPI-TEST SHOP"], b, ids["IMPS-TEST IN"], "confirmed", "manual", None)])
    out = tmp_path / "t.csv"

    backup.write_csv(db, out)
    _, rows = read_csv(out)

    category = active_categories().get("groceries")
    assert category is not None
    assert rows[0] == {
        "Id": str(ids["UPI-TEST SHOP"]), "Date": "2026-01-09", "Account": "Test Savings", "Narration": "UPI-TEST SHOP",
        "Reference": "REF1", "Debit": "123.45", "Credit": "", "Balance": "876.55", "Channel": "UPI",
        "Category": category.label, "Category set by": "rule", "Person": "Test Shop", "Note": "weekly shop",
        "Flags": "balance-break", "Transfer": "confirmed",
    }
    assert rows[1]["Transfer"] == "confirmed" and rows[1]["Category"] == "" and rows[1]["Category set by"] == ""


def test_text_that_a_spreadsheet_would_run_as_a_formula_is_defused(db: sqlite3.Connection, tmp_path: Path) -> None:
    a = savings(db, "=Test Account")
    add_import(db, a, [NewTxn("2026-01-05", "debit", 100, None, '=HYPERLINK("http://x")', "+REF"),
                       NewTxn("2026-01-06", "debit", 100, None, "UPI-NORMAL TEXT", "-1"),
                       NewTxn("2026-01-07", "debit", 100, None, "@SUM(A1)", None)])
    out = tmp_path / "t.csv"
    backup.write_csv(db, out)
    _, rows = read_csv(out)
    assert [r["Narration"] for r in rows] == ["'=HYPERLINK(\"http://x\")", "UPI-NORMAL TEXT", "'@SUM(A1)"]
    assert [r["Reference"] for r in rows] == ["'+REF", "'-1", ""]
    assert rows[0]["Account"] == "'=Test Account"


def test_a_narration_with_commas_quotes_and_newlines_stays_in_one_cell(db: sqlite3.Connection, tmp_path: Path) -> None:
    narration = 'UPI-TEST, "QUOTED"\nSECOND LINE'
    add_import(db, savings(db), [NewTxn("2026-01-05", "debit", 100, None, narration, None)])
    out = tmp_path / "t.csv"
    backup.write_csv(db, out)
    assert read_csv(out)[1][0]["Narration"] == narration


# --- the backup zip ---

def zip_names(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as z:
        return sorted(z.namelist())


def test_the_backup_holds_the_database_the_csv_and_every_stored_file(db: sqlite3.Connection, tmp_path: Path,
                                                                     isolated: Path) -> None:
    acc = savings(db)
    add_import(db, acc, [NewTxn("2026-01-05", "debit", 100, 900, "UPI-TEST ONE", None)], b"first invented statement", "a")
    add_import(db, acc, [NewTxn("2026-01-06", "debit", 100, 800, "UPI-TEST TWO", None)], b"second invented statement", "b")
    orphan = storage.put(b"a file no import names").file_hash  # left by a commit that failed
    (isolated / f"{orphan}.0a1b2c3d.part").write_bytes(b"half")  # an unfinished write is not a stored file
    out = tmp_path / "backup.zip"

    summary = backup.write_backup(db, out)

    stored = storage.names()
    assert len(stored) == 3 and orphan in stored
    assert zip_names(out) == sorted(["backup.json", "fintrack.db", "transactions.csv", *(f"uploads/{n}" for n in stored)])
    assert (summary.transactions, summary.files, summary.missing) == (2, 3, ())
    with zipfile.ZipFile(out) as z:
        for n in stored:
            assert z.read(f"uploads/{n}") == storage.read(n)


def test_the_database_in_the_backup_matches_the_live_one(db: sqlite3.Connection, tmp_path: Path) -> None:
    add_import(db, savings(db), [NewTxn("2026-01-05", "debit", 100, 900, "UPI-TEST ONE", None)])
    out = tmp_path / "backup.zip"
    backup.write_backup(db, out)
    with zipfile.ZipFile(out) as z:
        z.extract("fintrack.db", tmp_path / "restored")
    copy = sqlite3.connect(tmp_path / "restored" / "fintrack.db")
    try:
        assert copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert copy.execute('SELECT narration, amount_paise FROM "transaction"').fetchall() == [("UPI-TEST ONE", 100)]
    finally:
        copy.close()


def test_the_csv_in_the_backup_is_the_same_export(db: sqlite3.Connection, tmp_path: Path) -> None:
    add_import(db, savings(db), [NewTxn("2026-01-05", "debit", 100, 900, "UPI-TEST ONE", None)])
    csv_out, zip_out = tmp_path / "t.csv", tmp_path / "backup.zip"
    backup.write_csv(db, csv_out)
    backup.write_backup(db, zip_out)
    with zipfile.ZipFile(zip_out) as z:
        assert z.read("transactions.csv") == csv_out.read_bytes()


def test_a_file_the_database_expects_but_the_disk_lacks_is_reported(db: sqlite3.Connection, tmp_path: Path) -> None:
    acc = savings(db)
    add_import(db, acc, [NewTxn("2026-01-05", "debit", 100, 900, "ONE", None)], b"kept statement", "a")
    add_import(db, acc, [NewTxn("2026-01-06", "debit", 100, 800, "TWO", None)], seed="b")  # no file on disk
    add_import(db, acc, [NewTxn("2026-01-07", "debit", 100, 700, "THREE", None)], seed="c")
    db.execute('UPDATE "import" SET file_deleted_at = ? WHERE file_name = ?', (LATER, "c.xlsx"))  # on purpose

    summary = backup.write_backup(db, tmp_path / "backup.zip")

    assert (summary.files, summary.missing) == (1, ("b" * 64,))  # the deliberate deletion is not "missing"


def test_a_backup_with_no_uploads_folder_still_works(db: sqlite3.Connection, tmp_path: Path, isolated: Path) -> None:
    assert not isolated.exists()
    summary = backup.write_backup(db, tmp_path / "backup.zip")
    assert (summary.files, summary.transactions) == (0, 0)
    assert zip_names(tmp_path / "backup.zip") == ["backup.json", "fintrack.db", "transactions.csv"]


def test_backup_json_says_what_the_backup_holds(db: sqlite3.Connection, tmp_path: Path) -> None:
    add_import(db, savings(db), [NewTxn("2026-01-05", "debit", 100, 900, "ONE", None)], b"kept statement")
    out = tmp_path / "backup.zip"
    backup.write_backup(db, out)
    with zipfile.ZipFile(out) as z:
        info = json.loads(z.read("backup.json"))
    assert info["transactions"] == 1 and info["files"] == 1 and info["missing_files"] == []
    assert info["schema_version"] == db.execute("PRAGMA user_version").fetchone()[0]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}.*", info["created_at"])


def test_a_backup_never_overwrites_a_file(db: sqlite3.Connection, tmp_path: Path) -> None:
    out = tmp_path / "backup.zip"
    out.write_bytes(b"keep me")
    with pytest.raises(FileExistsError):
        backup.write_backup(db, out)
    assert out.read_bytes() == b"keep me"


# --- the downloads ---

def test_both_downloads_need_a_session(anon: TestClient) -> None:
    assert anon.get("/api/backup/transactions.csv").status_code == 401
    assert anon.get("/api/backup/zip").status_code == 401


def test_the_csv_downloads_as_an_attachment(client: TestClient, db: sqlite3.Connection, tmp_path: Path) -> None:
    add_import(db, savings(db), [NewTxn("2026-01-05", "debit", 12_345, 87_655, "UPI-TEST ONE", None)])
    r = client.get("/api/backup/transactions.csv")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert re.fullmatch(r'attachment; filename="fintrack-transactions-\d{4}-\d{2}-\d{2}\.csv"', r.headers["content-disposition"])
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.content.decode("utf-8").startswith(BOM + "Id,Date,Account")
    assert "UPI-TEST ONE" in r.text and "123.45" in r.text
    assert scratch_files(tmp_path) == []  # the temporary copy is gone


def test_the_zip_downloads_as_an_attachment_and_opens(client: TestClient, db: sqlite3.Connection, tmp_path: Path) -> None:
    add_import(db, savings(db), [NewTxn("2026-01-05", "debit", 100, 900, "UPI-TEST ONE", None)], b"kept statement")
    r = client.get("/api/backup/zip")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/zip"
    assert re.fullmatch(r'attachment; filename="fintrack-backup-\d{4}-\d{2}-\d{2}\.zip"', r.headers["content-disposition"])
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        assert z.testzip() is None
        assert {"backup.json", "fintrack.db", "transactions.csv"} <= set(z.namelist())
        assert len([n for n in z.namelist() if n.startswith("uploads/")]) == 1
    assert scratch_files(tmp_path) == []


def test_a_failed_backup_leaves_no_temporary_file(client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_: object, **__: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(backup, "write_backup", boom)
    with pytest.raises(OSError):
        client.get("/api/backup/zip")
    assert scratch_files(tmp_path) == []
