"""The log of saves on the link screen, and who owns a UPI ID. Nothing here decides who may own what: the caller does."""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from app.repo.db import utc_now


@dataclass(frozen=True)
class Save:
    id: int
    kind: str  # link | mine
    owner_party_id: int
    payee_id: int | None
    undone: bool


def create_save(conn: sqlite3.Connection, kind: str, owner_party_id: int, payee_id: int | None = None) -> int:
    cur = conn.execute("INSERT INTO link_save (kind, owner_party_id, payee_id, created_at) VALUES (?, ?, ?, ?)",
                       (kind, owner_party_id, payee_id, utc_now()))
    return int(cur.lastrowid or 0)


def get_save(conn: sqlite3.Connection, save_id: int) -> Save | None:
    r = conn.execute("SELECT id, kind, owner_party_id, payee_id, undone_at IS NOT NULL FROM link_save WHERE id = ?",
                     (save_id,)).fetchone()
    return None if r is None else Save(r[0], r[1], r[2], r[3], bool(r[4]))


def mark_undone(conn: sqlite3.Connection, save_id: int) -> None:
    conn.execute("UPDATE link_save SET undone_at = ? WHERE id = ?", (utc_now(), save_id))


def note_row(conn: sqlite3.Connection, save_id: int, txn_id: int, previous_person_id: int | None) -> None:
    conn.execute("INSERT INTO link_save_row (save_id, txn_id, prev_person_id) VALUES (?, ?, ?)",
                 (save_id, txn_id, previous_person_id))


def saved_rows(conn: sqlite3.Connection, save_id: int) -> list[tuple[int, int | None]]:
    """(row, the person it had before) for each row the save set, in row order."""
    return [(r[0], r[1]) for r in conn.execute(
        "SELECT txn_id, prev_person_id FROM link_save_row WHERE save_id = ? ORDER BY txn_id", (save_id,))]


def held_by_later_save(conn: sqlite3.Connection, save_id: int, txn_id: int) -> bool:
    """True when a newer save that is not undone also set this row, so the newer one decides what it holds."""
    return conn.execute(
        "SELECT 1 FROM link_save_row r JOIN link_save s ON s.id = r.save_id"
        " WHERE r.txn_id = ? AND r.save_id > ? AND s.undone_at IS NULL LIMIT 1", (txn_id, save_id)).fetchone() is not None


def pass_previous_on(conn: sqlite3.Connection, save_id: int, txn_id: int, previous_person_id: int | None) -> None:
    """When a save is undone but a newer one holds the row, the newer save inherits the person this one had restored,
    so undoing it later does not bring back a link that was taken back."""
    conn.execute(
        "UPDATE link_save_row SET prev_person_id = ? WHERE txn_id = ? AND save_id = ("
        " SELECT MIN(r.save_id) FROM link_save_row r JOIN link_save s ON s.id = r.save_id"
        " WHERE r.txn_id = ? AND r.save_id > ? AND s.undone_at IS NULL)", (previous_person_id, txn_id, txn_id, save_id))


def is_marked_mine(conn: sqlite3.Connection, payee_id: int) -> bool:
    """True while a 'mine' save for this payee has not been undone."""
    return conn.execute("SELECT 1 FROM link_save WHERE kind = 'mine' AND payee_id = ? AND undone_at IS NULL LIMIT 1",
                        (payee_id,)).fetchone() is not None


def owner_of(conn: sqlite3.Connection, alias_id: int) -> int | None:
    r = conn.execute("SELECT owner_party_id FROM clue_owner WHERE alias_id = ?", (alias_id,)).fetchone()
    return None if r is None else int(r[0])


def person_owners(conn: sqlite3.Connection, vpas: Sequence[str]) -> dict[str, int]:
    """The person who owns each UPI ID among `vpas` (normalised). An ID owned by the user, or by nobody, is left out."""
    ids = sorted(set(vpas))
    out: dict[str, int] = {}
    for i in range(0, len(ids), 500):  # well under SQLite's variable limit
        part = ids[i:i + 500]
        marks = ", ".join("?" * len(part))
        for value, owner in conn.execute(
                "SELECT a.value, o.owner_party_id FROM clue_owner o JOIN party_alias a ON a.id = o.alias_id"
                f" JOIN party p ON p.id = o.owner_party_id WHERE p.kind = 'person' AND a.kind = 'vpa' AND a.value IN ({marks})",
                part):
            out[value] = owner
    return out


def set_owner(conn: sqlite3.Connection, alias_id: int, owner_party_id: int, save_id: int) -> None:
    """Make a person (or the user) the owner of a UPI ID. Account numbers and names are shared between people, so only
    a vpa alias can be owned; an ID that already has an owner raises sqlite3.IntegrityError."""
    kinds = conn.execute("SELECT a.kind, p.kind FROM party_alias a, party p WHERE a.id = ? AND p.id = ?",
                         (alias_id, owner_party_id)).fetchone()
    if kinds is None or kinds[0] != "vpa" or kinds[1] not in ("person", "self"):
        raise ValueError("only a UPI ID can be owned, and only by a person or the user")
    conn.execute("INSERT INTO clue_owner (alias_id, owner_party_id, save_id, created_at) VALUES (?, ?, ?, ?)",
                 (alias_id, owner_party_id, save_id, utc_now()))


def remove_owners(conn: sqlite3.Connection, save_id: int) -> int:
    """Drop the owners this save set. Returns how many."""
    return conn.execute("DELETE FROM clue_owner WHERE save_id = ?", (save_id,)).rowcount
