"""Accounts the user holds, and the balances observed for them (account_snapshot)."""

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime

from app.repo.db import clean_name

_ACCOUNT = "id, owner_party_id, kind, bank, name, account_no_masked, parent_account_id"
_SNAPSHOT = "id, account_id, import_id, snapshot_date, balance_paise, source, created_at"


@dataclass(frozen=True)
class Account:
    id: int
    owner_party_id: int
    kind: str  # savings | current | deposit | cash | credit_card
    bank: str | None  # bank profile name; None for cash
    name: str
    account_no_masked: str | None
    parent_account_id: int | None  # a MOD deposit points at the savings account it sweeps from


@dataclass(frozen=True)
class Snapshot:
    id: int
    account_id: int
    import_id: int | None  # None for a manual entry
    snapshot_date: str  # ISO date
    balance_paise: int
    source: str  # statement_header | statement_footer | manual
    created_at: str  # ISO 8601 UTC


def create_account(conn: sqlite3.Connection, owner_party_id: int, kind: str, name: str, bank: str | None = None,
                   account_no_masked: str | None = None, parent_account_id: int | None = None) -> Account:
    name = clean_name(name)
    cur = conn.execute(
        "INSERT INTO account (owner_party_id, kind, bank, name, account_no_masked, parent_account_id)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (owner_party_id, kind, bank, name, account_no_masked, parent_account_id),
    )
    assert cur.lastrowid is not None
    return Account(cur.lastrowid, owner_party_id, kind, bank, name, account_no_masked, parent_account_id)


def get_account(conn: sqlite3.Connection, account_id: int) -> Account | None:
    row = conn.execute(f"SELECT {_ACCOUNT} FROM account WHERE id = ?", (account_id,)).fetchone()
    return None if row is None else Account(*row)


def list_accounts(conn: sqlite3.Connection) -> list[Account]:
    return [Account(*r) for r in conn.execute(f"SELECT {_ACCOUNT} FROM account ORDER BY id")]


def rename_account(conn: sqlite3.Connection, account_id: int, name: str) -> Account | None:
    name = clean_name(name)
    conn.execute("UPDATE account SET name = ? WHERE id = ?", (name, account_id))
    return get_account(conn, account_id)


# --- snapshots ---

def add_snapshot(conn: sqlite3.Connection, account_id: int, snapshot_date: str, balance_paise: int, source: str,
                 import_id: int | None = None) -> bool:
    """Record an observed balance. One per account, date and source: a re-import adds nothing and
    returns False."""
    if type(balance_paise) is not int:  # bool and float must not slip in as paise
        raise TypeError("balance must be integer paise")
    cur = conn.execute(
        "INSERT INTO account_snapshot (account_id, import_id, snapshot_date, balance_paise, source, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
        (account_id, import_id, snapshot_date, balance_paise, source, datetime.now(UTC).isoformat()),
    )
    return cur.rowcount == 1


def latest_snapshot(conn: sqlite3.Connection, account_id: int) -> Snapshot | None:
    """The newest snapshot by date; on the same date a statement figure beats a manual one."""
    row = conn.execute(
        f"SELECT {_SNAPSHOT} FROM account_snapshot WHERE account_id = ?"
        " ORDER BY snapshot_date DESC, CASE WHEN source = 'manual' THEN 1 ELSE 0 END, id DESC LIMIT 1",
        (account_id,),
    ).fetchone()
    return None if row is None else Snapshot(*row)
