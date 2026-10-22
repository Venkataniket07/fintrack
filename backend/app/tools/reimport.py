"""Load every statement in a folder into a scratch FinTrack v2 database and print counts only.

    python -m app.tools.reimport [folder] [--db PATH] [--password PW]

Defaults: <project>/test-data into <project>/review/fintrack_v2.db (git-ignored). The database file must
not exist yet; nothing is deleted. Spreadsheets load before PDFs, one account per bank, then every
file is loaded a second time to show that a re-import adds nothing. The output is aggregates only: no
file names, narrations or amounts. This is a diagnostic: a file that fails its balance check is still
loaded and shown as "fail" (the import flow blocks it).
"""
import argparse
import hashlib
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from .. import checks, parsers
from ..repo import accounts, parties
from ..repo.db import connect
from ..repo.transactions import NewImport, NewTxn, insert_import
from .review import golden_rows

ROOT = Path(__file__).resolve().parents[3]
SUFFIXES = (".xlsx", ".xls", ".csv", ".pdf")


@dataclass(frozen=True)
class FileReport:
    bank: str | None
    file_type: str
    status: str  # imported | password needed | unsupported | bank not detected | unreadable
    rows: int = 0
    rows_new: int = 0
    rows_duplicate: int = 0
    balance_check: str = "not_run"


def _txns(df) -> list[NewTxn]:
    """Rows oldest first, whichever way the statement is sorted."""
    out: list[NewTxn] = []
    for r in golden_rows(df):
        dr, cr = r["debit_paise"], r["credit_paise"]
        if dr and cr:
            raise ValueError("row has both a debit and a credit")
        out.append(NewTxn(r["txn_date"], "debit" if dr else "credit", dr or cr, r["balance_paise"],
                          str(r["description"]), r["ref_no"]))
    if out and out[0].txn_date > out[-1].txn_date:
        out.reverse()
    return out


def _account_for(conn: sqlite3.Connection, bank: str) -> int:
    for a in accounts.list_accounts(conn):
        if a.bank == bank:
            return a.id
    return accounts.create_account(conn, parties.get_self_party(conn).id, "savings", f"{bank} account", bank).id


def _balance_check(df) -> tuple[str, int]:
    breaks = len(checks.balance_breaks(df)) if len(df) else 0
    failed = [c for c in df.attrs.get("checks") or [] if not c["ok"]]
    return ("pass" if not (breaks or failed or df.attrs.get("issues")) else "fail"), breaks


def load_file(conn: sqlite3.Connection, path: Path, password: str | None = None) -> FileReport:
    kind = path.suffix.lower().lstrip(".")
    if f".{kind}" not in SUFFIXES:
        return FileReport(None, kind, "unsupported")
    data = path.read_bytes()
    try:
        df, bank = parsers.parse_file(path.name, data, password)
        rows = _txns(df)
    except parsers.PasswordRequired:
        return FileReport(None, kind, "password needed")
    except ValueError:  # includes MoneyError
        return FileReport(None, kind, "unreadable")
    if bank is None:
        return FileReport(None, kind, "bank not detected", len(rows))
    check, breaks = _balance_check(df)
    controls = df.attrs.get("controls") or {}
    imp = NewImport(
        account_id=_account_for(conn, bank), bank=bank, bank_source="detected", bank_confidence=None,
        file_name=path.name, file_hash=hashlib.sha256(data).hexdigest(), file_type=kind,
        balance_check=check, balance_breaks=breaks,
        footer_opening_paise=controls.get("opening"), footer_debits_paise=controls.get("debits"),
        footer_credits_paise=controls.get("credits"), footer_closing_paise=controls.get("closing"),
        footer_dr_count=controls.get("dr_count"), footer_cr_count=controls.get("cr_count"),
    )
    res = insert_import(conn, imp, rows)
    return FileReport(bank, kind, "imported", len(rows), res.rows_new, res.rows_duplicate, check)


def load_folder(conn: sqlite3.Connection, folder: Path, password: str | None = None) -> list[FileReport]:
    """Spreadsheets first (the primary input, so their wording is kept), then PDFs; folders are skipped."""
    files = sorted((p for p in folder.iterdir() if p.is_file()), key=lambda p: (p.suffix.lower() == ".pdf", p.name))
    return [load_file(conn, p, password) for p in files]


def _table(conn: sqlite3.Connection, reports: Sequence[FileReport]) -> list[str]:
    lines = [f"{(r.bank or '-'):<12} {r.file_type:<5} {r.status}" + (
        f"  rows {r.rows}  new {r.rows_new}  duplicate {r.rows_duplicate}  balance {r.balance_check}"
        if r.status == "imported" else "") for r in reports]
    lines.append("")
    for a in accounts.list_accounts(conn):
        stored = conn.execute('SELECT count(*) FROM "transaction" WHERE account_id = ?', (a.id,)).fetchone()[0]
        in_files = sum(r.rows for r in reports if r.bank == a.bank and r.status == "imported")
        lines.append(f"{a.bank:<12} stored {stored}  rows in files {in_files}  shared between files {in_files - stored}")
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("folder", nargs="?", default=str(ROOT / "test-data"))
    ap.add_argument("--db", default=str(ROOT / "review" / "fintrack_v2.db"))
    ap.add_argument("--password", help="for locked PDFs; used for this run only")
    a = ap.parse_args(argv)
    db = Path(a.db)
    if db.exists():
        ap.error(f"{db} already exists; pick a new path or delete it yourself")
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(str(db))
    try:
        first = load_folder(conn, Path(a.folder), a.password)
        print("\n".join(_table(conn, first)))
        again = sum(r.rows_new for r in load_folder(conn, Path(a.folder), a.password))
    finally:
        conn.close()
    print(f"\nsecond pass: {again} new rows (expected 0)")
    return 0 if again == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
