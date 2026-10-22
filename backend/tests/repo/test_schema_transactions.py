"""schema.sql: transactions, the dedupe key, imports and undo that keeps shared rows.

INSERT_TXN, FIND_TXN, ATTACH and UNDO_IMPORT are the statements the repo layer must run; these tests
are their specification.
"""

import sqlite3

import pytest

from app.dedupe import dedupe_key
from tests.repo.conftest import NOW, add_account, add_import, add_link, add_txn, attach, count, insert

# Insert one statement row; a duplicate of a stored row is skipped (rowcount 0).
INSERT_TXN = (
    'INSERT INTO "transaction" (account_id, txn_date, direction, amount_paise, balance_paise, narration, ref_no,'
    " category_source, dedupe_key, created_at)"
    " VALUES (:account_id, :txn_date, :direction, :amount_paise, :balance_paise, :narration, :ref_no,"
    " 'none', :dedupe_key, :created_at)"
    " ON CONFLICT (account_id, dedupe_key) DO NOTHING"
)
# Then the id, new or existing, so import_transaction can link a row shared with an earlier import.
FIND_TXN = 'SELECT id FROM "transaction" WHERE account_id = :account_id AND dedupe_key = :dedupe_key'
ATTACH = ("INSERT INTO import_transaction (import_id, transaction_id) VALUES (:import_id, :transaction_id)"
          " ON CONFLICT DO NOTHING")

# Rows that only this import carries.
_EXCLUSIVE = (
    "SELECT it.transaction_id FROM import_transaction it WHERE it.import_id = :import_id"
    " AND NOT EXISTS (SELECT 1 FROM import_transaction o"
    " WHERE o.transaction_id = it.transaction_id AND o.import_id <> :import_id)"
)
# Undo an import, in one transaction, in this order. A confirmed transfer_link on an exclusive row
# makes step 2 fail (ON DELETE RESTRICT) and the whole undo rolls back; the service checks first
# and tells the user which links to remove. Suggested and rejected links on those rows go with them.
UNDO_IMPORT = [
    f"DELETE FROM transfer_link WHERE status <> 'confirmed'"
    f" AND (debit_txn_id IN ({_EXCLUSIVE}) OR credit_txn_id IN ({_EXCLUSIVE}))",
    f'DELETE FROM "transaction" WHERE id IN ({_EXCLUSIVE})',  # cascades their import_transaction rows
    "DELETE FROM import_transaction WHERE import_id = :import_id",  # the shared rows stay
    "DELETE FROM account_snapshot WHERE import_id = :import_id",
    "UPDATE \"import\" SET status = 'undone', undone_at = :now WHERE id = :import_id AND status = 'active'",
]


def undo(conn: sqlite3.Connection, imp: int) -> None:
    conn.execute("BEGIN")
    try:
        for sql in UNDO_IMPORT:
            conn.execute(sql, {"import_id": imp, "now": NOW})
    except sqlite3.Error:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def import_row(conn: sqlite3.Connection, imp: int, account: int, row: dict[str, object]) -> tuple[int, bool]:
    """Store one parsed row (paise columns) the way the import service will: (transaction id, is new)."""
    dr, cr = row["debit_paise"], row["credit_paise"]
    assert isinstance(dr, int) and isinstance(cr, int) and bool(dr) != bool(cr)  # F1: one side only
    params = {"account_id": account, "txn_date": row["txn_date"], "direction": "debit" if dr else "credit",
              "amount_paise": dr or cr, "balance_paise": row.get("balance_paise"), "narration": row["description"],
              "ref_no": row.get("ref_no"), "dedupe_key": dedupe_key(row, account), "created_at": NOW}
    new = conn.execute(INSERT_TXN, params).rowcount == 1
    tid = conn.execute(FIND_TXN, params).fetchone()[0]
    conn.execute(ATTACH, {"import_id": imp, "transaction_id": tid})
    return tid, new


SHEET = {"txn_date": "2026-01-05", "description": "UPI-TEST MERCHANT ONE-testmerchant1@okbank-PAYMENT",
         "debit_paise": 62050, "credit_paise": 0, "balance_paise": 900010, "ref_no": "600000000001"}
# The same transaction as the PDF reader returns it: other wording, a leaked header, rupee floats.
PDF = {"txn_date": "2026-01-05", "description": "UPI-TEST MERCHANT ONE-testmerchant1@okbank- PAYMENT Page 2",
       "debit": 620.5, "credit": 0.0, "balance": 9000.1, "debit_paise": 62050, "credit_paise": 0,
       "balance_paise": 900010, "ref_no": "600000000001"}


# --- direction and amount ---

@pytest.mark.parametrize("direction", ["both", "DEBIT", "", None])
def test_direction_rejected(db: sqlite3.Connection, direction: str | None) -> None:
    a = add_account(db)
    with pytest.raises(sqlite3.IntegrityError):
        add_txn(db, a, direction)


def test_both_sides_cannot_be_represented(db: sqlite3.Connection) -> None:
    cols = {r[1] for r in db.execute('PRAGMA table_info("transaction")')}
    assert {"direction", "amount_paise"} <= cols
    assert not cols & {"debit_paise", "credit_paise", "debit", "credit"}


@pytest.mark.parametrize("amount", [0, -100, 12.5, "12.5", None, "abc"])
def test_amount_rejected(db: sqlite3.Connection, amount: object) -> None:
    a = add_account(db)
    with pytest.raises(sqlite3.IntegrityError):
        add_txn(db, a, amount=amount)


@pytest.mark.parametrize("amount", [1, 2**62, 12.0, "1250"])
def test_amount_boundaries_accepted_as_integer(db: sqlite3.Connection, amount: object) -> None:
    """12.0 and '1250' convert losslessly to INTEGER under SQLite affinity; 12.5 does not."""
    a = add_account(db)
    t = add_txn(db, a, amount=amount)
    assert db.execute('SELECT typeof(amount_paise) FROM "transaction" WHERE id = ?', (t,)).fetchone()[0] == "integer"


@pytest.mark.parametrize("balance", [12.5, "12.5", "abc"])
def test_balance_must_be_integer(db: sqlite3.Connection, balance: object) -> None:
    a = add_account(db)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        add_txn(db, a, balance=balance)


@pytest.mark.parametrize("balance", [None, 0, -50000])
def test_balance_may_be_missing_zero_or_overdrawn(db: sqlite3.Connection, balance: int | None) -> None:
    add_txn(db, add_account(db), balance=balance)


@pytest.mark.parametrize("date", ["05/01/2026", "2026-1-5", "2026-01-05T10:00", "", None])
def test_txn_date_must_be_iso(db: sqlite3.Connection, date: str | None) -> None:
    a = add_account(db)
    with pytest.raises(sqlite3.IntegrityError):
        add_txn(db, a, date=date)


@pytest.mark.parametrize(("key", "source"), [("food", "none"), (None, "rule"), (None, "manual"), ("food", "auto")])
def test_category_key_and_source_agree(db: sqlite3.Connection, key: str | None, source: str) -> None:
    a = add_account(db)
    t = add_txn(db, a)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        db.execute('UPDATE "transaction" SET category_key = ?, category_source = ? WHERE id = ?', (key, source, t))


def test_manual_category_is_distinguishable_from_rule(db: sqlite3.Connection) -> None:
    a = add_account(db)
    t1, t2 = add_txn(db, a, date="2026-01-05"), add_txn(db, a, date="2026-01-06")
    db.execute("UPDATE \"transaction\" SET category_key = 'food', category_source = 'manual' WHERE id = ?", (t1,))
    db.execute("UPDATE \"transaction\" SET category_key = 'shopping', category_source = 'rule' WHERE id = ?", (t2,))
    # re-categorisation touches only non-manual rows
    db.execute("UPDATE \"transaction\" SET category_key = 'other', category_source = 'rule'"
               " WHERE category_source <> 'manual'")
    got = db.execute('SELECT category_key FROM "transaction" ORDER BY id').fetchall()
    assert got == [("food",), ("other",)]


# --- dedupe key ---

def test_identical_dedupe_key_rejected_in_one_account(db: sqlite3.Connection) -> None:
    a = add_account(db)
    add_txn(db, a, dedupe="a" * 40)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        add_txn(db, a, dedupe="a" * 40, narration="different wording")
    add_txn(db, add_account(db, name="Test Current"), dedupe="a" * 40)  # boundary: another account


@pytest.mark.parametrize("dedupe", ["", "abc", "a" * 41, None])
def test_dedupe_key_must_be_a_sha1(db: sqlite3.Connection, dedupe: str | None) -> None:
    a = add_account(db)
    with pytest.raises(sqlite3.IntegrityError):
        db.execute('INSERT INTO "transaction" (account_id, txn_date, direction, amount_paise, narration,'
                   " category_source, dedupe_key, created_at) VALUES (?, '2026-01-05', 'debit', 100, 'X', 'none', ?, ?)",
                   (a, dedupe, NOW))


def test_pdf_and_sheet_of_one_transaction_store_one_row(db: sqlite3.Connection) -> None:
    a = add_account(db)
    xl, pdf = add_import(db, a, "xlsx"), add_import(db, a, "pdf")
    t1, new1 = import_row(db, xl, a, SHEET)
    t2, new2 = import_row(db, pdf, a, PDF)
    assert (new1, new2) == (True, False)
    assert t1 == t2
    assert count(db, "transaction") == 1
    assert db.execute("SELECT import_id FROM import_transaction ORDER BY import_id").fetchall() == [(xl,), (pdf,)]


def test_same_day_identical_rows_kept_by_occurrence(db: sqlite3.Connection) -> None:
    """Without a balance, two identical rows on a day differ only by the occurrence counter."""
    a = add_account(db)
    imp = add_import(db, a)
    row = {**SHEET, "balance_paise": None}
    _, n0 = import_row(db, imp, a, {**row, "_occ": 0})
    _, n1 = import_row(db, imp, a, {**row, "_occ": 1})
    _, again = import_row(db, imp, a, {**row, "_occ": 1})
    assert (n0, n1, again) == (True, True, False)
    assert count(db, "transaction") == 2


def test_null_balance_cannot_bypass_the_key(db: sqlite3.Connection) -> None:
    """A UNIQUE over component columns would let two NULL-balance copies in; the stored key does not."""
    a = add_account(db)
    k = dedupe_key({**SHEET, "balance_paise": None}, a)
    add_txn(db, a, balance=None, dedupe=k)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        add_txn(db, a, balance=None, dedupe=k)


def test_null_balance_rows_differ_by_narration(db: sqlite3.Connection) -> None:
    a = add_account(db)
    imp = add_import(db, a)
    row = {**SHEET, "balance_paise": None}
    import_row(db, imp, a, row)
    _, new = import_row(db, imp, a, {**row, "description": "NEFT-TEST USER TWO"})
    assert new


# --- import ---

def import_params(**over: object) -> dict[str, object]:
    base: dict[str, object] = {
        "account_id": None, "bank": "hdfc", "bank_source": "detected", "bank_confidence": 90,
        "file_name": "statement.xlsx", "file_hash": "f" * 64, "file_type": "xlsx", "rows_new": 2,
        "rows_duplicate": 0, "balance_check": "pass", "balance_breaks": 0, "footer_opening_paise": 100000,
        "footer_debits_paise": 5000, "footer_credits_paise": 0, "footer_closing_paise": 95000,
        "footer_dr_count": 2, "footer_cr_count": 0, "status": "active", "created_at": NOW, "undone_at": None,
    }
    return base | over


def add_import_row(conn: sqlite3.Connection, **over: object) -> int:
    p = import_params(**over)
    cols = ", ".join(p)
    return insert(conn, f'INSERT INTO "import" ({cols}) VALUES ({", ".join("?" * len(p))})', tuple(p.values()))


def test_import_with_footer_figures_accepted(db: sqlite3.Connection) -> None:
    a = add_account(db)
    add_import_row(db, account_id=a)
    add_import_row(db, account_id=a, footer_opening_paise=None, footer_debits_paise=None, footer_credits_paise=None,
                   footer_closing_paise=None, footer_dr_count=None, footer_cr_count=None, bank_confidence=None,
                   bank_source="user", balance_check="not_run")  # boundary: a statement with no footer
    add_import_row(db, account_id=a, footer_opening_paise=-2500, balance_check="fail", balance_breaks=2)
    add_import_row(db, account_id=a)  # boundary: the same file again is allowed (all duplicates)
    assert count(db, "import") == 4


@pytest.mark.parametrize("over", [
    {"account_id": None},
    {"bank_source": "guess"},
    {"bank_confidence": 101},
    {"bank_confidence": 0.9},
    {"file_hash": "abc"},
    {"file_type": "doc"},
    {"rows_new": -1},
    {"rows_duplicate": 1.5},
    {"balance_check": "pass", "balance_breaks": 1},
    {"balance_check": "fail", "balance_breaks": 0},
    {"footer_debits_paise": 12.5},
    {"footer_closing_paise": "12.5"},
    {"footer_credits_paise": -1},
    {"status": "deleted"},
    {"status": "undone"},
    {"status": "active", "undone_at": NOW},
    {"created_at": "2026-01-01"},
])
def test_import_rules(db: sqlite3.Connection, over: dict[str, object]) -> None:
    a = add_account(db)
    with pytest.raises(sqlite3.IntegrityError):
        add_import_row(db, **({"account_id": a} | over))


# --- foreign keys ---

def test_orphans_rejected(db: sqlite3.Connection) -> None:
    a = add_account(db)
    t = add_txn(db, a)
    imp = add_import(db, a)
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        add_txn(db, 9999)
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        db.execute('UPDATE "transaction" SET party_id = 9999 WHERE id = ?', (t,))
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        attach(db, imp, 9999)
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        attach(db, 9999, t)
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        add_import(db, 9999)


def test_account_with_rows_cannot_be_deleted(db: sqlite3.Connection) -> None:
    a = add_account(db)
    add_txn(db, a)
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        db.execute("DELETE FROM account WHERE id = ?", (a,))


def test_deleting_a_counterparty_unsets_it_on_rows(db: sqlite3.Connection) -> None:
    a = add_account(db)
    t = add_txn(db, a)
    p = insert(db, "INSERT INTO party (kind, name) VALUES ('merchant', 'Test Merchant One')")
    db.execute('UPDATE "transaction" SET party_id = ? WHERE id = ?', (p, t))
    db.execute("DELETE FROM party WHERE id = ?", (p,))
    assert db.execute('SELECT party_id FROM "transaction" WHERE id = ?', (t,)).fetchone() == (None,)


def test_import_with_rows_cannot_be_hard_deleted(db: sqlite3.Connection) -> None:
    a = add_account(db)
    imp = add_import(db, a)
    attach(db, imp, add_txn(db, a))
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        db.execute('DELETE FROM "import" WHERE id = ?', (imp,))
    undo(db, imp)
    db.execute('DELETE FROM "import" WHERE id = ?', (imp,))  # an undone import has nothing left


# --- undo keeps shared rows ---

def setup_shared(db: sqlite3.Connection) -> tuple[int, int, int, int, int, int]:
    """Savings imported as xlsx and pdf: `shared` in both, one row only in each. `shared` is the
    debit leg of a confirmed transfer to a current account. Returns (xl, pdf, shared, only_xl, only_pdf, link)."""
    sav, cur = add_account(db), add_account(db, "current", "Test Current", "indian_bank")
    xl, pdf, other = add_import(db, sav, "xlsx"), add_import(db, sav, "pdf"), add_import(db, cur, "xls")
    shared = add_txn(db, sav, date="2026-01-05", amount=50000, balance=100000)
    only_xl = add_txn(db, sav, date="2026-01-04", balance=150000)
    only_pdf = add_txn(db, sav, date="2026-01-06", balance=90000)
    credit = add_txn(db, cur, "credit", 50000, "2026-01-05", 200000)
    for imp, t in ((xl, shared), (xl, only_xl), (pdf, shared), (pdf, only_pdf), (other, credit)):
        attach(db, imp, t)
    db.execute("INSERT INTO account_snapshot (account_id, import_id, snapshot_date, balance_paise, source, created_at)"
               " VALUES (?, ?, '2026-01-31', 90000, 'statement_footer', ?)", (sav, xl, NOW))
    link = add_link(db, sav, cur, 50000, shared, credit, "confirmed")
    return xl, pdf, shared, only_xl, only_pdf, link


def ids(conn: sqlite3.Connection) -> set[int]:
    return {r[0] for r in conn.execute('SELECT id FROM "transaction"')}


def test_undo_keeps_rows_shared_with_another_import(db: sqlite3.Connection) -> None:
    xl, pdf, shared, only_xl, only_pdf, link = setup_shared(db)
    before = ids(db)
    undo(db, xl)
    assert ids(db) == before - {only_xl}
    assert {shared, only_pdf} <= ids(db)
    assert db.execute("SELECT status FROM transfer_link WHERE id = ?", (link,)).fetchone() == ("confirmed",)
    assert db.execute("SELECT count(*) FROM import_transaction WHERE import_id = ?", (xl,)).fetchone() == (0,)
    assert db.execute("SELECT transaction_id FROM import_transaction WHERE import_id = ? ORDER BY transaction_id",
                      (pdf,)).fetchall() \
        == [(shared,), (only_pdf,)]
    assert db.execute('SELECT status FROM "import" WHERE id = ?', (xl,)).fetchone() == ("undone",)
    assert count(db, "account_snapshot") == 0


def test_undo_blocked_by_a_confirmed_link_then_allowed_after_unlinking(db: sqlite3.Connection) -> None:
    xl, pdf, shared, _, only_pdf, link = setup_shared(db)
    undo(db, xl)
    before = ids(db)
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        undo(db, pdf)  # `shared` is now only in pdf and carries a confirmed link
    assert ids(db) == before  # rolled back whole
    assert db.execute('SELECT status FROM "import" WHERE id = ?', (pdf,)).fetchone() == ("active",)
    db.execute("DELETE FROM transfer_link WHERE id = ?", (link,))  # the user unlinks
    undo(db, pdf)
    assert not ids(db) & {shared, only_pdf}
    assert count(db, "transaction") == 1  # the current account's credit, from its own import


def test_undo_removes_suggested_and_rejected_links_on_its_rows(db: sqlite3.Connection) -> None:
    sav, cur = add_account(db), add_account(db, "current", "Test Current")
    imp, other = add_import(db, sav), add_import(db, cur)
    d1, d2 = add_txn(db, sav, date="2026-01-05"), add_txn(db, sav, date="2026-01-06")
    c1 = add_txn(db, cur, "credit", date="2026-01-05")
    attach(db, imp, d1)
    attach(db, imp, d2)
    attach(db, other, c1)
    add_link(db, sav, cur, 10000, d1, c1, "suggested")
    add_link(db, sav, cur, 10000, d2, c1, "rejected")
    undo(db, imp)
    assert count(db, "transfer_link") == 0
    assert ids(db) == {c1}


def test_undo_twice_changes_nothing(db: sqlite3.Connection) -> None:
    xl, *_ = setup_shared(db)
    undo(db, xl)
    before = ids(db)
    undo(db, xl)
    assert ids(db) == before
