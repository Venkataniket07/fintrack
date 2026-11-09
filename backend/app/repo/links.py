"""The log of saves on the link screen, and who owns a UPI ID. Nothing here decides who may own what: the caller does."""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from app.repo.db import utc_now
from app.repo.parties import resolve


@dataclass(frozen=True)
class Save:
    id: int
    kind: str  # link | mine
    owner_party_id: int
    payee_id: int | None  # None for a UPI ID the user said is theirs, and once the payee is gone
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


def marked_mine(conn: sqlite3.Connection) -> list[tuple[int, int, str]]:
    """(payee, save, when) for each payee marked as the user's own whose mark has not been undone, newest first."""
    return [(r[0], r[1], r[2]) for r in conn.execute(
        "SELECT payee_id, id, created_at FROM link_save"
        " WHERE kind = 'mine' AND payee_id IS NOT NULL AND undone_at IS NULL ORDER BY id DESC")]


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


def owned_vpas(conn: sqlite3.Connection, owner_party_id: int) -> list[str]:
    """The UPI IDs (normalised) this party owns, by value."""
    return [r[0] for r in conn.execute(
        "SELECT a.value FROM clue_owner o JOIN party_alias a ON a.id = o.alias_id"
        " WHERE o.owner_party_id = ? AND a.kind = 'vpa' ORDER BY a.value", (owner_party_id,))]


def _check_ownable(conn: sqlite3.Connection, alias_id: int, owner_party_id: int) -> None:
    kinds = conn.execute("SELECT a.kind, p.kind FROM party_alias a, party p WHERE a.id = ? AND p.id = ?",
                         (alias_id, owner_party_id)).fetchone()
    if kinds is None or kinds[0] != "vpa" or kinds[1] not in ("person", "self"):
        raise ValueError("only a UPI ID can be owned, and only by a person or the user")


def set_owner(conn: sqlite3.Connection, alias_id: int, owner_party_id: int, save_id: int) -> None:
    """Make a person (or the user) the owner of a UPI ID. Account numbers and names are shared between people, so only
    a vpa alias can be owned; an ID that already has an owner raises sqlite3.IntegrityError."""
    _check_ownable(conn, alias_id, owner_party_id)
    conn.execute("INSERT INTO clue_owner (alias_id, owner_party_id, save_id, created_at) VALUES (?, ?, ?, ?)",
                 (alias_id, owner_party_id, save_id, utc_now()))


def take_over(conn: sqlite3.Connection, alias_id: int, owner_party_id: int, save_id: int) -> None:
    """Give a UPI ID that has an owner to another owner, keeping the old one so the save's Undo can give it back."""
    _check_ownable(conn, alias_id, owner_party_id)
    conn.execute(
        "INSERT INTO clue_owner_prev (alias_id, owner_party_id, save_id, taken_by_save_id, created_at)"
        " SELECT alias_id, owner_party_id, save_id, ?, created_at FROM clue_owner WHERE alias_id = ?",
        (save_id, alias_id))
    conn.execute("UPDATE clue_owner SET owner_party_id = ?, save_id = ?, created_at = ? WHERE alias_id = ?",
                 (owner_party_id, save_id, utc_now(), alias_id))


def remove_owners(conn: sqlite3.Connection, save_id: int) -> int:
    """Take back the UPI IDs this save owns: one it took over goes back to the owner it had, any other loses its owner.
    Where a newer save took over an ID this save owned, the newer one inherits what this save had replaced, so an
    undone link does not come back later. Returns how many IDs this save owned now."""
    for prev_id, alias_id, taker in conn.execute(
            "SELECT id, alias_id, taken_by_save_id FROM clue_owner_prev WHERE save_id = ?", (save_id,)).fetchall():
        conn.execute("DELETE FROM clue_owner_prev WHERE id = ?", (prev_id,))
        conn.execute("UPDATE clue_owner_prev SET taken_by_save_id = ? WHERE alias_id = ? AND taken_by_save_id = ?",
                     (taker, alias_id, save_id))
    held = conn.execute("SELECT alias_id FROM clue_owner WHERE save_id = ?", (save_id,)).fetchall()
    for (alias_id,) in held:
        prev = conn.execute("SELECT id, owner_party_id, save_id, created_at FROM clue_owner_prev"
                            " WHERE alias_id = ? AND taken_by_save_id = ?", (alias_id, save_id)).fetchone()
        if prev is None:
            conn.execute("DELETE FROM clue_owner WHERE alias_id = ?", (alias_id,))
        else:
            conn.execute("DELETE FROM clue_owner_prev WHERE id = ?", (prev[0],))
            conn.execute("UPDATE clue_owner SET owner_party_id = ?, save_id = ?, created_at = ? WHERE alias_id = ?",
                         (resolve(conn, prev[1]), prev[2], prev[3], alias_id))  # the old owner may have been merged
    return len(held)


@dataclass(frozen=True)
class RecentLink:
    id: int  # the save, for its Undo
    at: str
    person_id: int
    rows: int  # rows the save gave the person
    upi_ids: int  # UPI IDs the save made the person's
    payees: tuple[str, ...]  # the payees of those rows, most rows first, three at most


def recent_links(conn: sqlite3.Connection, limit: int) -> list[RecentLink]:
    """The link saves not undone, newest first. A 'mine' save is the user's own mark and has its own list."""
    out: list[RecentLink] = []
    for save_id, at, person, rows, upi_ids in conn.execute(
            "SELECT s.id, s.created_at, s.owner_party_id,"
            " (SELECT count(*) FROM link_save_row r WHERE r.save_id = s.id),"
            " (SELECT count(*) FROM clue_owner o WHERE o.save_id = s.id)"
            " FROM link_save s WHERE s.kind = 'link' AND s.undone_at IS NULL ORDER BY s.id DESC LIMIT ?",
            (limit,)).fetchall():
        payees = tuple(r[0] for r in conn.execute(
            'SELECT p.name FROM link_save_row r JOIN "transaction" t ON t.id = r.txn_id'
            " JOIN party p ON p.id = t.party_id WHERE r.save_id = ? GROUP BY p.id"
            " ORDER BY count(*) DESC, p.name LIMIT 3", (save_id,)))
        out.append(RecentLink(save_id, at, person, rows, upi_ids, payees))
    return out
