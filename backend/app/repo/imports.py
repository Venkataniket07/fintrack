"""The import history, and the figures statement coverage is built from. Writing an import is in
app.repo.transactions."""

import sqlite3
from dataclasses import dataclass
from typing import Any

from app.repo.db import transaction, utc_now

_IMPORT = ("i.id, i.account_id, a.name, i.bank, i.file_name, i.file_type, i.file_hash, i.file_size, i.file_deleted_at,"
           " i.period_from, i.period_to, i.rows_new, i.rows_duplicate, i.balance_check, i.balance_breaks,"
           " i.breaks_accepted, i.status, i.created_at, i.undone_at")


@dataclass(frozen=True)
class ImportRecord:
    id: int
    account_id: int
    account_name: str
    bank: str
    file_name: str
    file_type: str
    file_hash: str
    file_size: int | None  # None: made before original files were kept, so there is none
    file_deleted_at: str | None  # when the user deleted the stored file
    period_from: str | None
    period_to: str | None
    rows_new: int
    rows_duplicate: int
    balance_check: str  # pass | fail | not_run
    balance_breaks: int
    breaks_accepted: bool
    status: str  # active | undone
    created_at: str
    undone_at: str | None


def _record(r: tuple[Any, ...]) -> ImportRecord:
    return ImportRecord(r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9], r[10], r[11], r[12], r[13], r[14],
                        bool(r[15]), r[16], r[17], r[18])


def list_imports(conn: sqlite3.Connection) -> list[ImportRecord]:
    """Every import, undone ones too, newest first."""
    return [_record(r) for r in conn.execute(
        f'SELECT {_IMPORT} FROM "import" i JOIN account a ON a.id = i.account_id ORDER BY i.created_at DESC, i.id DESC')]


def get_import(conn: sqlite3.Connection, import_id: int) -> ImportRecord | None:
    row = conn.execute(f'SELECT {_IMPORT} FROM "import" i JOIN account a ON a.id = i.account_id WHERE i.id = ?',
                       (import_id,)).fetchone()
    return None if row is None else _record(row)


def mark_hooks_done(conn: sqlite3.Connection, import_id: int) -> None:
    """Record that the after-import steps (payees, transfers, recurring, people) finished for this import."""
    conn.execute('UPDATE "import" SET hooks_done_at = ? WHERE id = ? AND hooks_done_at IS NULL', (utc_now(), import_id))


def hooks_state(conn: sqlite3.Connection, import_id: int) -> tuple[str, bool] | None:
    """(status, whether the after-import steps finished) for an import; None when there is no such import."""
    row = conn.execute('SELECT status, hooks_done_at IS NOT NULL FROM "import" WHERE id = ?', (import_id,)).fetchone()
    return None if row is None else (row[0], bool(row[1]))


def awaiting_hooks(conn: sqlite3.Connection) -> list[int]:
    """Ids of active imports whose after-import steps have not finished, oldest first."""
    return [r[0] for r in conn.execute("SELECT id FROM \"import\" WHERE status = 'active' AND hooks_done_at IS NULL ORDER BY id")]


def mark_file_deleted(conn: sqlite3.Connection, file_hash: str) -> int:
    """Record that the stored file is gone for every import of it that had one. Rows are untouched.
    Returns how many imports were marked; one already marked keeps its first time."""
    cur = conn.execute('UPDATE "import" SET file_deleted_at = ? WHERE file_hash = ? AND file_size IS NOT NULL'
                       " AND file_deleted_at IS NULL", (utc_now(), file_hash))
    return cur.rowcount


def mark_files_deleted(conn: sqlite3.Connection, hashes: list[str]) -> None:
    now = utc_now()
    with transaction(conn):
        for start in range(0, len(hashes), 500):
            batch = hashes[start:start + 500]
            placeholders = ",".join("?" for _ in batch)
            conn.execute(f'UPDATE "import" SET file_deleted_at = ? WHERE file_hash IN ({placeholders})'
                         ' AND file_deleted_at IS NULL', (now, *batch))


@dataclass(frozen=True)
class UndoCounts:
    rows_removed: int
    rows_kept: int  # rows another import still carries
    snapshots_removed: int
    confirmed_links_removed: int
    other_links_removed: int  # suggested and rejected


# The rows only this import carries. A row another import also carries is not here, so it stays.
_OWN = ("WITH own (id) AS (SELECT it.transaction_id FROM import_transaction it WHERE it.import_id = :i AND NOT EXISTS"
        " (SELECT 1 FROM import_transaction o WHERE o.transaction_id = it.transaction_id AND o.import_id <> :i))")
_ON_OWN = "(debit_txn_id IN (SELECT id FROM own) OR credit_txn_id IN (SELECT id FROM own))"


def own_confirmed_links(conn: sqlite3.Connection, import_id: int) -> int:
    """Confirmed transfer links that have a leg on a row only this import carries."""
    return conn.execute(f"{_OWN} SELECT count(*) FROM transfer_link WHERE status = 'confirmed' AND {_ON_OWN}",
                        {"i": import_id}).fetchone()[0]


@dataclass(frozen=True)
class HandEdits:
    manual_category_rows: int
    note_rows: int
    manual_person_rows: int
    rows_edited: int  # rows with at least one of the three
    rejected_pairs: int  # transfer pairs the user said are not transfers


def own_hand_edits(conn: sqlite3.Connection, import_id: int) -> HandEdits:
    """The user's own choices on the rows only this import carries: an undo removes them with the rows."""
    p = {"i": import_id}
    cat, note, person, any_ = conn.execute(
        f"{_OWN} SELECT coalesce(sum(category_source = 'manual'), 0), coalesce(sum(note IS NOT NULL), 0),"
        " coalesce(sum(person_source = 'manual'), 0),"
        " coalesce(sum(category_source = 'manual' OR note IS NOT NULL OR person_source = 'manual'), 0)"
        ' FROM "transaction" WHERE id IN (SELECT id FROM own)', p).fetchone()
    rejected = conn.execute(f"{_OWN} SELECT count(*) FROM transfer_link WHERE status = 'rejected' AND {_ON_OWN}", p).fetchone()[0]
    return HandEdits(cat, note, person, any_, rejected)


def undo_import(conn: sqlite3.Connection, import_id: int) -> UndoCounts:
    """Remove what the import added and mark it undone. Run inside a transaction. The rows only this import
    carries go, with every transfer link on them (the caller decides whether a confirmed one may); shared
    rows stay. The statement snapshots go. The import record and its stored file stay."""
    p = {"i": import_id}
    own = [r[0] for r in conn.execute(f"{_OWN} SELECT id FROM own", p)]
    total = conn.execute("SELECT count(*) FROM import_transaction WHERE import_id = ?", (import_id,)).fetchone()[0]
    by_status = dict(conn.execute(f"{_OWN} SELECT status, count(*) FROM transfer_link WHERE {_ON_OWN} GROUP BY status", p))
    ids = [(i, i) for i in own]
    conn.executemany("DELETE FROM transfer_link WHERE debit_txn_id = ? OR credit_txn_id = ?", ids)
    conn.executemany('DELETE FROM "transaction" WHERE id = ?', [(i,) for i in own])  # its import_transaction rows go too
    conn.execute("DELETE FROM import_transaction WHERE import_id = ?", (import_id,))  # the shared ones
    snaps = conn.execute("DELETE FROM account_snapshot WHERE import_id = ?", (import_id,)).rowcount
    conn.execute('UPDATE "import" SET status = \'undone\', undone_at = ? WHERE id = ?', (utc_now(), import_id))
    confirmed = by_status.get("confirmed", 0)
    return UndoCounts(len(own), total - len(own), snaps, confirmed, sum(by_status.values()) - confirmed)


@dataclass(frozen=True)
class CoverageInput:
    import_id: int
    account_id: int
    period_from: str
    period_to: str
    opening_paise: int | None  # the bank's printed opening balance, else worked out from the first row
    closing_paise: int | None  # the bank's printed closing balance, else the last row's balance


# The first (MIN) and the last (MAX) row of each import, by date then id. A row shared with another import belongs
# to both. The bare columns come from the row that holds the MIN or MAX of the key; one pass, no sort of the rows
# (window functions ranked every row twice: seconds at 500,000 rows).
_END = (
    "SELECT it.import_id, t.direction, t.amount_paise, t.balance_paise, {pick}(t.txn_date || printf('%012d', t.id))"
    ' FROM import_transaction it JOIN "transaction" t ON t.id = it.transaction_id'
    ' JOIN "import" i ON i.id = it.import_id WHERE i.status = \'active\' AND i.period_from IS NOT NULL'
    " GROUP BY it.import_id"
)


def coverage_inputs(conn: sqlite3.Connection) -> list[CoverageInput]:
    """Active imports that have a period, with the balances at both ends of each."""
    opening: dict[int, int | None] = {}
    closing: dict[int, int | None] = {}
    for import_id, direction, amount, balance, _ in conn.execute(_END.format(pick="MIN")):
        # the balance before the first row: after it, undo that row
        opening[import_id] = None if balance is None else balance + (amount if direction == "debit" else -amount)
    for import_id, _, _, balance, _ in conn.execute(_END.format(pick="MAX")):
        closing[import_id] = balance
    out: list[CoverageInput] = []
    for r in conn.execute('SELECT id, account_id, period_from, period_to, footer_opening_paise, footer_closing_paise'
                          ' FROM "import" WHERE status = \'active\' AND period_from IS NOT NULL ORDER BY id'):
        i = r[0]
        out.append(CoverageInput(i, r[1], r[2], r[3], r[4] if r[4] is not None else opening.get(i),
                                 r[5] if r[5] is not None else closing.get(i)))
    return out
