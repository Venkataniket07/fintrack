"""Imports and their transactions: one confirmed import in, rows deduplicated per account."""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from app.dedupe import dedupe_key
from app.repo.db import require_paise, transaction, utc_now

ROW_FLAGS = ("balance-break", "long-narration", "header-text")  # what "transaction".flags may hold


@dataclass(frozen=True)
class NewImport:
    account_id: int
    bank: str  # profile name, or 'generic'
    bank_source: str  # detected | user
    bank_confidence: int | None
    file_name: str
    file_hash: str  # sha256 hex
    file_type: str  # pdf | xlsx | xls | csv
    balance_check: str = "not_run"  # pass | fail | not_run
    balance_breaks: int = 0
    # footer figures the bank printed; None when the statement has none
    footer_opening_paise: int | None = None
    footer_debits_paise: int | None = None
    footer_credits_paise: int | None = None
    footer_closing_paise: int | None = None
    footer_dr_count: int | None = None
    footer_cr_count: int | None = None
    file_size: int | None = None  # bytes of the stored original
    period_from: str | None = None  # ISO dates, both or neither
    period_to: str | None = None
    breaks_accepted: bool = False  # the user chose "Import anyway"; only with balance_check 'fail'


@dataclass(frozen=True)
class NewTxn:
    txn_date: str  # ISO date
    direction: str  # debit | credit
    amount_paise: int  # positive
    balance_paise: int | None  # running balance; None when the statement has none
    narration: str
    ref_no: str | None
    flags: tuple[str, ...] = ()  # from ROW_FLAGS
    channel: str | None = None  # read from the narration
    category_key: str | None = None
    category_source: str = "none"  # none | rule


@dataclass(frozen=True)
class ImportResult:
    import_id: int
    rows_new: int
    rows_duplicate: int


@dataclass(frozen=True)
class Transaction:
    id: int
    account_id: int
    txn_date: str
    direction: str
    amount_paise: int
    balance_paise: int | None
    narration: str
    ref_no: str | None
    channel: str | None
    party_id: int | None
    category_key: str | None
    category_source: str  # none | rule | manual


_TXN = ("id, account_id, txn_date, direction, amount_paise, balance_paise, narration, ref_no, channel, party_id,"
        " category_key, category_source")


def _keys(account_id: int, rows: Sequence[NewTxn]) -> list[str]:
    """Dedupe key per row. Rows identical on date, amounts and balance (or narration without one) are
    numbered 0, 1, 2... in file order, so a repeated payment is kept and a re-import maps onto the same keys."""
    seen: dict[str, int] = {}
    keys: list[str] = []
    for r in rows:
        fields = {
            "txn_date": r.txn_date,
            "debit_paise": r.amount_paise if r.direction == "debit" else 0,
            "credit_paise": r.amount_paise if r.direction == "credit" else 0,
            "balance_paise": r.balance_paise,
            "description": r.narration,
        }
        base = dedupe_key({**fields, "_occ": 0}, account_id)
        occ = seen.get(base, 0)
        seen[base] = occ + 1
        keys.append(base if occ == 0 else dedupe_key({**fields, "_occ": occ}, account_id))
    return keys


def insert_import(conn: sqlite3.Connection, imp: NewImport, rows: Sequence[NewTxn]) -> ImportResult:
    """Record one import and its rows, all or nothing.

    `rows` must be oldest first (the importer reverses a descending statement). A row whose key the
    account already has is not stored again, but this import is still linked to the existing row, so a
    PDF and a spreadsheet of one period share their transactions.
    """
    for r in rows:
        require_paise(r.amount_paise, "amount")
        if r.balance_paise is not None:
            require_paise(r.balance_paise, "balance")
        if any(f not in ROW_FLAGS for f in r.flags) or len(set(r.flags)) != len(r.flags):
            raise ValueError(f"row flags must be distinct names from {ROW_FLAGS}")
    if any(a.txn_date > b.txn_date for a, b in zip(rows, rows[1:])):
        raise ValueError("rows must be oldest first")
    keys = _keys(imp.account_id, rows)
    now = utc_now()

    with transaction(conn):  # a savepoint when the caller already has a transaction open
        import_id = _insert_import_row(conn, imp, now)
        new = 0
        for r, key in zip(rows, keys):
            cur = conn.execute(
                'INSERT INTO "transaction" (account_id, txn_date, direction, amount_paise, balance_paise, narration,'
                " ref_no, flags, channel, category_key, category_source, dedupe_key, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT (account_id, dedupe_key) DO NOTHING",
                (imp.account_id, r.txn_date, r.direction, r.amount_paise, r.balance_paise, r.narration, r.ref_no,
                 ",".join(r.flags) or None, r.channel, r.category_key, r.category_source, key, now),
            )
            new += cur.rowcount
            txn_id = conn.execute('SELECT id FROM "transaction" WHERE account_id = ? AND dedupe_key = ?',
                                  (imp.account_id, key)).fetchone()[0]
            conn.execute("INSERT INTO import_transaction (import_id, transaction_id) VALUES (?, ?)"
                         " ON CONFLICT DO NOTHING", (import_id, txn_id))
        conn.execute('UPDATE "import" SET rows_new = ?, rows_duplicate = ? WHERE id = ?',
                     (new, len(rows) - new, import_id))
    return ImportResult(import_id, new, len(rows) - new)


def _insert_import_row(conn: sqlite3.Connection, imp: NewImport, now: str) -> int:
    cur = conn.execute(
        'INSERT INTO "import" (account_id, bank, bank_source, bank_confidence, file_name, file_hash, file_type,'
        " rows_new, rows_duplicate, balance_check, balance_breaks, footer_opening_paise, footer_debits_paise,"
        " footer_credits_paise, footer_closing_paise, footer_dr_count, footer_cr_count, file_size, period_from,"
        " period_to, breaks_accepted, status, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)",
        (imp.account_id, imp.bank, imp.bank_source, imp.bank_confidence, imp.file_name, imp.file_hash,
         imp.file_type, imp.balance_check, imp.balance_breaks, imp.footer_opening_paise, imp.footer_debits_paise,
         imp.footer_credits_paise, imp.footer_closing_paise, imp.footer_dr_count, imp.footer_cr_count,
         imp.file_size, imp.period_from, imp.period_to, int(imp.breaks_accepted), now),
    )
    assert cur.lastrowid is not None
    return cur.lastrowid


@dataclass(frozen=True)
class ImportRef:
    id: int
    account_id: int
    created_at: str  # ISO 8601 UTC


_CHUNK = 500  # keys per query, well under SQLite's variable limit


def count_existing(conn: sqlite3.Connection, account_id: int, rows: Sequence[NewTxn]) -> int:
    """How many of `rows` (oldest first) the account already has: what an import of them would skip."""
    keys = _keys(account_id, rows)
    found = 0
    for i in range(0, len(keys), _CHUNK):
        part = keys[i:i + _CHUNK]
        marks = ", ".join("?" * len(part))
        found += conn.execute(
            f'SELECT count(*) FROM "transaction" WHERE account_id = ? AND dedupe_key IN ({marks})',
            (account_id, *part)).fetchone()[0]
    return found


def active_imports_with_hash(conn: sqlite3.Connection, file_hash: str) -> list[ImportRef]:
    """Imports of exactly this file that have not been undone, newest first."""
    return [ImportRef(*r) for r in conn.execute(
        'SELECT id, account_id, created_at FROM "import" WHERE file_hash = ? AND status = \'active\''
        " ORDER BY created_at DESC, id DESC", (file_hash,))]


def list_transactions(conn: sqlite3.Connection, account_id: int | None = None) -> list[Transaction]:
    """One account's rows, or every row when `account_id` is None."""
    if account_id is None:
        rows = conn.execute(f'SELECT {_TXN} FROM "transaction" ORDER BY account_id, txn_date, id')
    else:
        rows = conn.execute(f'SELECT {_TXN} FROM "transaction" WHERE account_id = ? ORDER BY txn_date, id',
                            (account_id,))
    return [Transaction(*r) for r in rows]


@dataclass(frozen=True)
class CategoryUpdate:
    txn_id: int
    channel: str | None
    category_key: str | None
    category_source: str  # none | rule; manual edits have their own path


def set_categories(conn: sqlite3.Connection, updates: Sequence[CategoryUpdate]) -> None:
    """Apply rule results, all or nothing. A row categorised by hand keeps its category; its channel,
    which is read from the narration and not a choice, is still updated."""
    if any(u.category_source == "manual" for u in updates):
        raise ValueError("set_categories writes rule results only, never a manual category")
    conn.execute("BEGIN")
    try:
        conn.executemany(
            'UPDATE "transaction" SET channel = ?,'
            " category_key = CASE WHEN category_source = 'manual' THEN category_key ELSE ? END,"
            " category_source = CASE WHEN category_source = 'manual' THEN category_source ELSE ? END"
            " WHERE id = ?",
            [(u.channel, u.category_key, u.category_source, u.txn_id) for u in updates],
        )
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
