"""Transfer links between the user's own accounts: reading the rows a matcher may pair, and writing and
deciding links. Nothing here confirms a link by itself; the caller says which status to set."""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from app.repo.db import transaction, utc_now
from app.transfer_match import MAX_DAYS
from app.repo.transactions import _TXN, Transaction, _txn

_LINK = ("l.id, l.amount_paise, l.debit_account_id, l.debit_txn_id, l.credit_account_id, l.credit_txn_id,"
         " l.status, l.source, l.score, l.created_at, l.decided_at")
_T = ", ".join(f"t.{c.strip()}" for c in _TXN.split(","))
_LIVE = "status IN ('suggested', 'confirmed')"
_CHUNK = 500  # ids per query, well under SQLite's variable limit
STATUSES = ("suggested", "confirmed", "rejected")
MISSED_TRANSFER = "missed_transfer"  # review_label.kind of a near-miss pair the user was asked about
OWN_VPA = "own_vpa"  # review_label.kind of a UPI ID the user was asked about; the label is on its alias, not on rows


class LinkConflict(Exception):
    """A row is already in a live link, or the legs do not fit (amount, direction or account)."""


@dataclass(frozen=True)
class Link:
    id: int
    amount_paise: int
    debit_account_id: int
    debit_txn_id: int | None  # None: the debit side is an account with no statement row
    credit_account_id: int
    credit_txn_id: int | None
    status: str  # suggested | confirmed | rejected
    source: str  # matcher | manual
    score: int | None  # 0..100 for the matcher's suggestions
    created_at: str
    decided_at: str | None


@dataclass(frozen=True)
class NewLink:
    amount_paise: int
    debit_account_id: int
    debit_txn_id: int | None
    credit_account_id: int
    credit_txn_id: int | None
    status: str  # suggested for the matcher; confirmed for a link the user made by hand
    source: str  # matcher | manual
    score: int | None


@dataclass(frozen=True)
class FreeRow:
    """A statement row that is in no live link, with its account's masked number and kind."""
    txn: Transaction
    account_no: str | None
    account_kind: str


def free_rows(conn: sqlite3.Connection) -> list[FreeRow]:
    """Every row that is in no suggested or confirmed link: what a matcher may pair."""
    rows = conn.execute(
        f'SELECT {_T}, a.account_no_masked, a.kind FROM "transaction" t JOIN account a ON a.id = t.account_id'
        f" WHERE NOT EXISTS (SELECT 1 FROM transfer_link l WHERE l.{_LIVE} AND (l.debit_txn_id = t.id OR l.credit_txn_id = t.id))"
        " ORDER BY t.id")
    return [FreeRow(_txn(r[:-2]), r[-2], r[-1]) for r in rows]


def matchable_rows(conn: sqlite3.Connection, cash: bool) -> list[FreeRow]:
    """The free rows the matcher can do anything with, so it does not read and parse a whole history for each import:
    a row with an opposite-direction free row of the same amount in another account within `MAX_DAYS`, an SBI sweep
    debit, and (`cash`, when there is one cash account to match to) a savings or current row that is or may be an
    ATM or cash-deposit row. It only narrows: the matcher's own rules decide, and any other free row could not have
    been used. A row with no stored channel is kept for cash because the matcher reads its channel from the text."""
    live = f"EXISTS (SELECT 1 FROM transfer_link l WHERE l.{_LIVE} AND (l.debit_txn_id = {{0}}.id OR l.credit_txn_id = {{0}}.id))"
    rows = conn.execute(
        f'SELECT {_T}, a.account_no_masked, a.kind FROM "transaction" t JOIN account a ON a.id = t.account_id'
        f" WHERE NOT {live.format('t')} AND ("
        '   EXISTS (SELECT 1 FROM "transaction" o WHERE o.amount_paise = t.amount_paise AND o.direction <> t.direction'
        "     AND o.account_id <> t.account_id"
        f"     AND o.txn_date BETWEEN date(t.txn_date, '-{MAX_DAYS} days') AND date(t.txn_date, '+{MAX_DAYS} days')"
        f"     AND NOT {live.format('o')})"
        "   OR (t.direction = 'debit' AND upper(t.narration) LIKE '%SWEEP%')"
        "   OR (? AND a.kind IN ('savings', 'current') AND (t.channel IS NULL OR t.channel IN ('ATM', 'CDM', 'CASH'))))"
        " ORDER BY t.id", (cash,))
    return [FreeRow(_txn(r[:-2]), r[-2], r[-1]) for r in rows]


def rejected_pairs(conn: sqlite3.Connection) -> set[tuple[int, int]]:
    """(debit id, credit id) of every two-sided link the user rejected."""
    return {(d, c) for d, c in conn.execute(
        "SELECT debit_txn_id, credit_txn_id FROM transfer_link"
        " WHERE status = 'rejected' AND debit_txn_id IS NOT NULL AND credit_txn_id IS NOT NULL")}


def rejected_one_sided(conn: sqlite3.Connection) -> set[tuple[int, int]]:
    """(row id, account id) of every one-sided link the user rejected; the row is the debit side."""
    return {(t, a) for t, a in conn.execute(
        "SELECT debit_txn_id, credit_account_id FROM transfer_link"
        " WHERE status = 'rejected' AND debit_txn_id IS NOT NULL AND credit_txn_id IS NULL")}


def rejected_one_sided_credits(conn: sqlite3.Connection) -> set[tuple[int, int]]:
    """(row id, account id) of every one-sided link the user rejected; the row is the credit side."""
    return {(t, a) for t, a in conn.execute(
        "SELECT credit_txn_id, debit_account_id FROM transfer_link"
        " WHERE status = 'rejected' AND credit_txn_id IS NOT NULL AND debit_txn_id IS NULL")}


def cash_accounts(conn: sqlite3.Connection) -> list[int]:
    """Ids of the cash accounts, oldest first."""
    return [r[0] for r in conn.execute("SELECT id FROM account WHERE kind = 'cash' ORDER BY id")]


def deposits_by_parent(conn: sqlite3.Connection) -> dict[int, list[int]]:
    """Deposit account ids by the account they sweep from."""
    out: dict[int, list[int]] = {}
    for parent, dep in conn.execute(
            "SELECT parent_account_id, id FROM account WHERE kind = 'deposit' AND parent_account_id IS NOT NULL ORDER BY id"):
        out.setdefault(parent, []).append(dep)
    return out


def insert_links(conn: sqlite3.Connection, links: Sequence[NewLink]) -> list[int]:
    """Write the links, all or nothing, and return their ids in order. A decided link gets its time now.
    LinkConflict when a row is already in a live link or the legs do not fit."""
    now = utc_now()
    ids: list[int] = []
    try:
        with transaction(conn):
            for n in links:
                cur = conn.execute(
                    "INSERT INTO transfer_link (amount_paise, debit_account_id, debit_txn_id, credit_account_id,"
                    " credit_txn_id, status, source, score, created_at, decided_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (n.amount_paise, n.debit_account_id, n.debit_txn_id, n.credit_account_id, n.credit_txn_id,
                     n.status, n.source, n.score, now, None if n.status == "suggested" else now))
                assert cur.lastrowid is not None
                ids.append(cur.lastrowid)
    except sqlite3.IntegrityError as e:
        raise LinkConflict("a row is already linked, or the legs do not fit") from e
    return ids


def get_link(conn: sqlite3.Connection, link_id: int) -> Link | None:
    r = conn.execute(f"SELECT {_LINK} FROM transfer_link l WHERE l.id = ?", (link_id,)).fetchone()
    return None if r is None else Link(*r)


def set_status(conn: sqlite3.Connection, link_id: int, expected: str, new: str) -> bool:
    """Move a link from `expected` to `new`; False when it is gone or no longer `expected`. A link
    that goes back to suggested loses its decision time. LinkConflict when `new` is live and a
    row has been linked elsewhere meanwhile."""
    try:
        with transaction(conn):
            return conn.execute(
                "UPDATE transfer_link SET status = ?, decided_at = ? WHERE id = ? AND status = ?",
                (new, None if new == "suggested" else utc_now(), link_id, expected)).rowcount == 1
    except sqlite3.IntegrityError as e:
        raise LinkConflict("a row of this link is now in another link") from e


def delete_link(conn: sqlite3.Connection, link_id: int) -> bool:
    with transaction(conn):
        return conn.execute("DELETE FROM transfer_link WHERE id = ?", (link_id,)).rowcount == 1


def list_links(conn: sqlite3.Connection, status: str, limit: int, offset: int) -> tuple[list[Link], int]:
    """One page of the links with `status`, the newest transaction date first, and how many there are."""
    total = conn.execute("SELECT count(*) FROM transfer_link WHERE status = ?", (status,)).fetchone()[0]
    rows = conn.execute(
        f'SELECT {_LINK} FROM transfer_link l LEFT JOIN "transaction" d ON d.id = l.debit_txn_id'
        ' LEFT JOIN "transaction" c ON c.id = l.credit_txn_id WHERE l.status = ?'
        " ORDER BY COALESCE(d.txn_date, c.txn_date) DESC, l.id DESC LIMIT ? OFFSET ?", (status, limit, offset))
    return [Link(*r) for r in rows], total


CHECKED_KEY = "transfers_checked_at"  # app_setting holds whole numbers, so the time is kept as epoch seconds


def set_checked(conn: sqlite3.Connection) -> None:
    """Note that transfers were just searched for, whether or not the search found anything."""
    at = int(datetime.fromisoformat(utc_now()).timestamp())
    conn.execute("INSERT INTO app_setting (key, value) VALUES (?, ?)"
                 " ON CONFLICT (key) DO UPDATE SET value = excluded.value", (CHECKED_KEY, at))


def last_checked(conn: sqlite3.Connection) -> str | None:
    """When transfers were last searched for, as ISO 8601 UTC; None before the first search."""
    row = conn.execute("SELECT value FROM app_setting WHERE key = ?", (CHECKED_KEY,)).fetchone()
    return None if row is None else datetime.fromtimestamp(row[0], UTC).isoformat()


def link_counts(conn: sqlite3.Connection) -> dict[str, int]:
    counts: dict[str, int] = dict.fromkeys(STATUSES, 0)
    for status, n in conn.execute("SELECT status, count(*) FROM transfer_link GROUP BY status"):
        counts[status] = n
    return counts


def live_links(conn: sqlite3.Connection, txn_ids: Sequence[int]) -> dict[int, tuple[int, str]]:
    """For each of these rows that is in a suggested or confirmed link: (link id, status)."""
    out: dict[int, tuple[int, str]] = {}
    ids = sorted(set(txn_ids))
    for i in range(0, len(ids), _CHUNK):
        part = ids[i:i + _CHUNK]
        marks = ", ".join("?" * len(part))
        for link_id, status, d, c in conn.execute(
                f"SELECT id, status, debit_txn_id, credit_txn_id FROM transfer_link WHERE {_LIVE}"
                f" AND (debit_txn_id IN ({marks}) OR credit_txn_id IN ({marks}))", (*part, *part)):
            for t in (d, c):
                if t in part:
                    out[t] = (link_id, status)
    return out


def link_scores(conn: sqlite3.Connection, link_ids: Sequence[int]) -> dict[int, int]:
    """The match score of each of these links that has one."""
    out: dict[int, int] = {}
    ids = sorted(set(link_ids))
    for i in range(0, len(ids), _CHUNK):
        part = ids[i:i + _CHUNK]
        marks = ", ".join("?" * len(part))
        out.update(conn.execute(f"SELECT id, score FROM transfer_link WHERE score IS NOT NULL AND id IN ({marks})", part))
    return out


def labelled_pairs(conn: sqlite3.Connection, kind: str) -> set[tuple[int, int]]:
    """(debit id, credit id) of every pair the user has answered, yes or no."""
    return {(d, c) for d, c in conn.execute(
        "SELECT debit_txn_id, credit_txn_id FROM review_label WHERE kind = ?", (kind,))}


def label_count(conn: sqlite3.Connection, kind: str) -> int:
    return conn.execute("SELECT count(*) FROM review_label WHERE kind = ?", (kind,)).fetchone()[0]


def confirmed_pair_rows(conn: sqlite3.Connection) -> list[tuple[int, Transaction]]:
    """(link id, row) for both rows of every confirmed link that has a statement row on each side."""
    rows = conn.execute(
        f'SELECT l.id, {_T} FROM transfer_link l JOIN "transaction" t ON t.id IN (l.debit_txn_id, l.credit_txn_id)'
        " WHERE l.status = 'confirmed' AND l.debit_txn_id IS NOT NULL AND l.credit_txn_id IS NOT NULL"
        " ORDER BY l.id, t.id")
    return [(r[0], _txn(r[1:])) for r in rows]


def confirmed_leg_ids(conn: sqlite3.Connection) -> set[int]:
    """Every statement row that is a leg of a confirmed link."""
    return {r[0] for r in conn.execute(
        "SELECT debit_txn_id FROM transfer_link WHERE status = 'confirmed' AND debit_txn_id IS NOT NULL"
        " UNION SELECT credit_txn_id FROM transfer_link WHERE status = 'confirmed' AND credit_txn_id IS NOT NULL")}


def self_transfer_ids_outside_confirmed(conn: sqlite3.Connection, key: str) -> list[int]:
    """Rows a rule put in category `key` that are a leg of no confirmed link, in id order. Chosen in SQL so an undo does
    not read every row while it holds the write lock."""
    return [r[0] for r in conn.execute(
        'SELECT id FROM "transaction" WHERE category_key = ? AND category_source = \'rule\''
        " AND id NOT IN (SELECT debit_txn_id FROM transfer_link WHERE status = 'confirmed' AND debit_txn_id IS NOT NULL"
        " UNION SELECT credit_txn_id FROM transfer_link WHERE status = 'confirmed' AND credit_txn_id IS NOT NULL)"
        " ORDER BY id", (key,))]


def is_confirmed_leg(conn: sqlite3.Connection, txn_id: int) -> bool:
    """Whether this row is a leg of a confirmed link."""
    return conn.execute(
        "SELECT 1 FROM transfer_link WHERE status = 'confirmed' AND ? IN (debit_txn_id, credit_txn_id)",
        (txn_id,)).fetchone() is not None


def alias_answers(conn: sqlite3.Connection, kind: str) -> dict[int, str]:
    """The user's answer on each UPI ID (alias id) asked about with this kind."""
    return {a: answer for a, answer in conn.execute(
        "SELECT alias_id, answer FROM review_label WHERE kind = ? AND alias_id IS NOT NULL", (kind,))}


def set_alias_answer(conn: sqlite3.Connection, kind: str, alias_id: int, answer: str) -> None:
    """Keep the user's answer on a UPI ID; a newer answer replaces the older one. Whether it may change is the caller's."""
    conn.execute(
        "INSERT INTO review_label (kind, alias_id, answer, created_at) VALUES (?, ?, ?, ?)"
        " ON CONFLICT (kind, alias_id) WHERE alias_id IS NOT NULL"
        " DO UPDATE SET answer = excluded.answer, created_at = excluded.created_at", (kind, alias_id, answer, utc_now()))


def pair_answer(conn: sqlite3.Connection, kind: str, debit_txn_id: int, credit_txn_id: int) -> str | None:
    """The user's answer on this pair, or None when it has none."""
    row = conn.execute("SELECT answer FROM review_label WHERE kind = ? AND debit_txn_id = ? AND credit_txn_id = ?",
                       (kind, debit_txn_id, credit_txn_id)).fetchone()
    return None if row is None else row[0]


def delete_pair_label(conn: sqlite3.Connection, kind: str, debit_txn_id: int, credit_txn_id: int) -> None:
    conn.execute("DELETE FROM review_label WHERE kind = ? AND debit_txn_id = ? AND credit_txn_id = ?",
                 (kind, debit_txn_id, credit_txn_id))


def delete_alias_no(conn: sqlite3.Connection, kind: str, alias_ids: Sequence[int]) -> int:
    """Remove the "no" kept on each of these UPI IDs (alias ids); an ID with no answer or another answer is left.
    Returns how many were removed."""
    ids = sorted(set(alias_ids))
    removed = 0
    for i in range(0, len(ids), _CHUNK):
        part = ids[i:i + _CHUNK]
        marks = ", ".join("?" * len(part))
        removed += conn.execute(
            f"DELETE FROM review_label WHERE kind = ? AND answer = 'no' AND alias_id IN ({marks})",
            [kind, *part]).rowcount
    return removed


def insert_label(conn: sqlite3.Connection, kind: str, debit_txn_id: int, credit_txn_id: int, answer: str) -> bool:
    """Keep the user's answer on a pair. False when the pair already has one, which is then left as it was."""
    try:
        conn.execute("INSERT INTO review_label (kind, debit_txn_id, credit_txn_id, answer, created_at)"
                     " VALUES (?, ?, ?, ?, ?)", (kind, debit_txn_id, credit_txn_id, answer, utc_now()))
    except sqlite3.IntegrityError as e:
        if "UNIQUE" in str(e):
            return False
        raise
    return True
