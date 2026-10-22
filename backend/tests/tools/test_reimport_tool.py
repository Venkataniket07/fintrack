"""app.tools.reimport: load a folder of statements into a scratch database, report counts only."""

import sqlite3
from pathlib import Path

import pytest

from app.repo import accounts, transactions
from app.repo.db import connect
from app.tools import reimport
from tests.fixtures import make
from tests.fixtures import statements as s


def folder(tmp_path: Path, fx: dict[str, bytes], *names: str) -> Path:
    src = tmp_path / "statements"
    src.mkdir()
    for n in names:
        (src / n).write_bytes(fx[n])
    return src


def stored(conn: sqlite3.Connection, bank: str) -> list[transactions.Transaction]:
    acc = [a for a in accounts.list_accounts(conn) if a.bank == bank]
    assert len(acc) == 1
    return transactions.list_transactions(conn, acc[0].id)


def test_pdf_and_spreadsheet_of_one_account_share_rows(tmp_path: Path, fx: dict[str, bytes]) -> None:
    src = folder(tmp_path, fx, "hdfc.pdf", "hdfc.xlsx")
    conn = connect(str(tmp_path / "scratch.db"))
    sheet, pdf = reimport.load_folder(conn, src)  # spreadsheets load first
    n = len(s.hdfc_rows())
    assert (sheet.file_type, pdf.file_type) == ("xlsx", "pdf")
    assert (sheet.rows, sheet.rows_new, sheet.rows_duplicate) == (n, n, 0)
    assert (pdf.rows, pdf.rows_new, pdf.rows_duplicate) == (n, 0, n)
    assert len(stored(conn, sheet.bank or "")) == n
    assert sheet.balance_check == "pass"


def test_one_account_per_bank(tmp_path: Path, fx: dict[str, bytes]) -> None:
    src = folder(tmp_path, fx, "hdfc.xlsx", "indian_bank_statement.xlsx", "sbi_statement.xlsx", "sbi.pdf")
    conn = connect(str(tmp_path / "scratch.db"))
    reports = reimport.load_folder(conn, src)
    assert all(r.status == "imported" for r in reports)
    assert len(accounts.list_accounts(conn)) == 3
    assert len(stored(conn, reports[0].bank or "")) == len(s.hdfc_rows())


def test_a_second_pass_adds_nothing(tmp_path: Path, fx: dict[str, bytes]) -> None:
    src = folder(tmp_path, fx, "hdfc.xlsx", "hdfc.pdf", "indian_bank.pdf")
    conn = connect(str(tmp_path / "scratch.db"))
    first = reimport.load_folder(conn, src)
    again = reimport.load_folder(conn, src)
    assert sum(r.rows_new for r in first) == len(s.hdfc_rows()) + len(s.indian_rows())
    assert sum(r.rows_new for r in again) == 0
    assert all(r.rows_duplicate == r.rows for r in again)


def test_a_descending_spreadsheet_loads_the_same_rows(tmp_path: Path, fx: dict[str, bytes]) -> None:
    conn = connect(str(tmp_path / "scratch.db"))
    reimport.load_folder(conn, folder(tmp_path, fx, "hdfc.xlsx"))
    other = tmp_path / "desc"
    other.mkdir()
    (other / "hdfc_desc.xlsx").write_bytes(fx["hdfc_desc.xlsx"])
    (res,) = reimport.load_folder(conn, other)
    assert (res.rows_new, res.rows_duplicate) == (0, len(s.hdfc_rows()))


def test_a_locked_pdf_needs_its_password(tmp_path: Path, fx: dict[str, bytes]) -> None:
    src = folder(tmp_path, fx, "hdfc_locked.pdf")
    conn = connect(str(tmp_path / "scratch.db"))
    (res,) = reimport.load_folder(conn, src)
    assert res.status == "password needed" and res.rows == 0
    assert conn.execute('SELECT count(*) FROM "import"').fetchone()[0] == 0
    (res,) = reimport.load_folder(conn, src, make.PW)
    assert res.status == "imported" and res.rows_new == len(s.hdfc_rows())


def test_files_that_are_not_statements_are_reported_not_loaded(tmp_path: Path, fx: dict[str, bytes]) -> None:
    src = folder(tmp_path, fx, "hdfc.xlsx")
    (src / "notes.txt").write_text("not a statement")
    (src / "golden").mkdir()
    conn = connect(str(tmp_path / "scratch.db"))
    statuses = sorted(r.status for r in reimport.load_folder(conn, src))
    assert statuses == ["imported", "unsupported"]


def test_a_file_failing_its_balance_check_is_loaded_and_marked(tmp_path: Path) -> None:
    rows = s.hdfc_rows()
    rows[2].bal += 100  # one balance off: continuity breaks
    src = tmp_path / "statements"
    src.mkdir()
    (src / "hdfc.xlsx").write_bytes(s.hdfc_xlsx(rows))
    conn = connect(str(tmp_path / "scratch.db"))
    (res,) = reimport.load_folder(conn, src)
    assert res.status == "imported" and res.balance_check == "fail"
    saved = conn.execute('SELECT balance_check, balance_breaks FROM "import"').fetchone()
    assert saved[0] == "fail" and saved[1] > 0


def test_main_prints_counts_only(tmp_path: Path, fx: dict[str, bytes], capsys: pytest.CaptureFixture[str]) -> None:
    src = folder(tmp_path, fx, "hdfc.xlsx", "hdfc.pdf")
    db = tmp_path / "out" / "fintrack_v2.db"
    assert reimport.main([str(src), "--db", str(db)]) == 0
    out = capsys.readouterr().out
    assert db.exists()
    assert "second pass" in out and "0 new" in out
    names = ["hdfc.xlsx", "hdfc.pdf", *(r.narr for r in s.hdfc_rows())]
    assert not [n for n in names if n in out]  # no file names, no narrations
    assert str(len(s.hdfc_rows())) in out


def test_main_will_not_touch_an_existing_database(tmp_path: Path, fx: dict[str, bytes]) -> None:
    src = folder(tmp_path, fx, "hdfc.xlsx")
    db = tmp_path / "fintrack_v2.db"
    db.write_bytes(b"keep me")
    with pytest.raises(SystemExit):
        reimport.main([str(src), "--db", str(db)])
    assert db.read_bytes() == b"keep me"
