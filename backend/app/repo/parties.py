"""Parties (the user, people, merchants, institutions) and the aliases that identify them."""

import sqlite3
from dataclasses import dataclass

from app.repo.db import clean_name


class AliasConflict(ValueError):
    """The alias already identifies a different party."""


@dataclass(frozen=True)
class Party:
    id: int
    kind: str  # self | person | merchant | institution
    name: str


@dataclass(frozen=True)
class Alias:
    id: int
    party_id: int
    kind: str  # vpa | account_no | name
    value: str  # normalised, see normalise_alias
    source: str  # auto | manual


def _party(row: tuple[int, str, str] | None) -> Party | None:
    return None if row is None else Party(*row)


def get_self_party(conn: sqlite3.Connection) -> Party:
    """The user. schema.sql seeds it, so it always exists."""
    party = _party(conn.execute("SELECT id, kind, name FROM party WHERE kind = 'self'").fetchone())
    if party is None:
        raise RuntimeError("the self party is missing; the database was not built from schema.sql")
    return party


def create_party(conn: sqlite3.Connection, kind: str, name: str) -> Party:
    name = clean_name(name)
    cur = conn.execute("INSERT INTO party (kind, name) VALUES (?, ?)", (kind, name))
    assert cur.lastrowid is not None
    return Party(cur.lastrowid, kind, name)


def get_party(conn: sqlite3.Connection, party_id: int) -> Party | None:
    return _party(conn.execute("SELECT id, kind, name FROM party WHERE id = ?", (party_id,)).fetchone())


def rename_party(conn: sqlite3.Connection, party_id: int, name: str) -> Party | None:
    name = clean_name(name)
    conn.execute("UPDATE party SET name = ? WHERE id = ?", (name, party_id))
    return get_party(conn, party_id)


# --- aliases ---

def normalise_alias(kind: str, value: str) -> str:
    """Canonical text for an alias, so one identity is one row: VPAs lower-case, masked account
    numbers upper-case, names lower-case with single spaces."""
    if kind == "name":
        return " ".join(value.lower().split())
    squeezed = "".join(value.split())
    return squeezed.upper() if kind == "account_no" else squeezed.lower()


def _alias(row: tuple[int, int, str, str, str]) -> Alias:
    return Alias(*row)


def add_alias(conn: sqlite3.Connection, party_id: int, kind: str, value: str, source: str) -> Alias:
    """Attach an alias to a party. The same alias on the same party is a no-op that returns the
    existing row; one that already identifies another party raises AliasConflict."""
    value = normalise_alias(kind, value)
    if not value:
        raise ValueError("alias must not be blank")
    conn.execute(
        "INSERT INTO party_alias (party_id, kind, value, source) VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
        (party_id, kind, value, source),
    )
    row = conn.execute(
        "SELECT id, party_id, kind, value, source FROM party_alias WHERE kind = ? AND value = ?", (kind, value)
    ).fetchone()
    alias = _alias(row)
    if alias.party_id != party_id:
        raise AliasConflict(f"{kind} alias already belongs to another party")
    return alias


def find_party_by_alias(conn: sqlite3.Connection, kind: str, value: str) -> Party | None:
    return _party(conn.execute(
        "SELECT p.id, p.kind, p.name FROM party_alias a JOIN party p ON p.id = a.party_id"
        " WHERE a.kind = ? AND a.value = ?", (kind, normalise_alias(kind, value))).fetchone())


def list_aliases(conn: sqlite3.Connection, party_id: int) -> list[Alias]:
    rows = conn.execute(
        "SELECT id, party_id, kind, value, source FROM party_alias WHERE party_id = ? ORDER BY id", (party_id,))
    return [_alias(r) for r in rows]
