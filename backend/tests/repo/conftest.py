"""A fresh tmp_path database opened with the repo's connect(), plus short insert helpers.

All data is invented.
"""

import hashlib
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.repo.db import SCHEMA, connect

NOW = "2026-01-01T00:00:00+00:00"


def apply_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA.read_text(encoding="utf-8"))


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    conn = connect(str(tmp_path / "fintrack_test.db"))
    yield conn
    conn.close()


def insert(conn: sqlite3.Connection, sql: str, params: tuple[object, ...] = ()) -> int:
    rid = conn.execute(sql, params).lastrowid
    assert rid is not None
    return rid


def self_id(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT id FROM party WHERE kind = 'self'").fetchone()[0]


def add_party(conn: sqlite3.Connection, name: str = "Test Merchant One", kind: str = "merchant") -> int:
    return insert(conn, "INSERT INTO party (kind, name) VALUES (?, ?)", (kind, name))


def add_account(conn: sqlite3.Connection, kind: str | None = "savings", name: str = "Test Savings",
                bank: str | None = "hdfc", parent: int | None = None) -> int:
    return insert(
        conn,
        "INSERT INTO account (owner_party_id, kind, bank, name, account_no_masked, parent_account_id)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (self_id(conn), kind, bank, name, "XXXXXXXXXX0001", parent),
    )


def key(*parts: object) -> str:
    """A 40-char stand-in dedupe key for tests that are not about the dedupe rule itself."""
    return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()


def add_txn(conn: sqlite3.Connection, account: int, direction: str | None = "debit", amount: object = 10000,
            date: str | None = "2026-01-05", balance: object = 90000, dedupe: str | None = None,
            narration: str = "UPI-TEST MERCHANT ONE") -> int:
    return insert(
        conn,
        'INSERT INTO "transaction" (account_id, txn_date, direction, amount_paise, balance_paise, narration,'
        " category_source, dedupe_key, created_at) VALUES (?, ?, ?, ?, ?, ?, 'none', ?, ?)",
        (account, date, direction, amount, balance, narration,
         dedupe or key(account, date, direction, amount, balance, narration), NOW),
    )


def add_import(conn: sqlite3.Connection, account: int, file_type: str = "xlsx") -> int:
    return insert(
        conn,
        'INSERT INTO "import" (account_id, bank, bank_source, bank_confidence, file_name, file_hash, file_type,'
        " rows_new, rows_duplicate, balance_check, balance_breaks, status, created_at)"
        " VALUES (?, 'hdfc', 'detected', 90, ?, ?, ?, 0, 0, 'pass', 0, 'active', ?)",
        (account, f"statement.{file_type}", hashlib.sha256(file_type.encode()).hexdigest(), file_type, NOW),
    )


def attach(conn: sqlite3.Connection, imp: int, txn: int) -> None:
    conn.execute("INSERT INTO import_transaction (import_id, transaction_id) VALUES (?, ?)", (imp, txn))


def add_link(conn: sqlite3.Connection, debit_account: int, credit_account: int, amount: int = 10000,
             debit_txn: int | None = None, credit_txn: int | None = None, status: str = "suggested") -> int:
    return insert(
        conn,
        "INSERT INTO transfer_link (amount_paise, debit_account_id, debit_txn_id, credit_account_id, credit_txn_id,"
        " status, source, score, created_at, decided_at) VALUES (?, ?, ?, ?, ?, ?, 'matcher', 80, ?, ?)",
        (amount, debit_account, debit_txn, credit_account, credit_txn, status, NOW,
         None if status == "suggested" else NOW),
    )


def count(conn: sqlite3.Connection, table: str) -> int:
    return conn.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0]  # table names are test constants
