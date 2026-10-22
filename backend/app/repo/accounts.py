"""Accounts the user holds, and the balances observed for them (account_snapshot)."""

import sqlite3
from dataclasses import dataclass

from app.repo import parties
from app.repo.db import clean_name, require_paise, utc_now

_ACCOUNT = ("id, owner_party_id, kind, bank, name, account_no_masked, parent_account_id, holder_name,"
            " holder_name_status")
_SNAPSHOT = "id, account_id, import_id, snapshot_date, balance_paise, source, created_at"


class NoSuggestion(ValueError):
    """The account has no own-name suggestion waiting for a decision."""


@dataclass(frozen=True)
class Account:
    id: int
    owner_party_id: int
    kind: str  # savings | current | deposit | cash | credit_card
    bank: str | None  # bank profile name; None for cash
    name: str
    account_no_masked: str | None
    parent_account_id: int | None  # a MOD deposit points at the savings account it sweeps from
    holder_name: str | None = None  # printed on the first import; see suggest_holder_name
    holder_name_status: str | None = None  # None | suggested | confirmed | rejected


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


def set_number_if_missing(conn: sqlite3.Connection, account_id: int, masked: str) -> bool:
    """Save the masked number a statement printed on an account that has none. A number already there is
    never replaced; False then, or when the account does not exist."""
    cur = conn.execute("UPDATE account SET account_no_masked = ? WHERE id = ? AND account_no_masked IS NULL",
                       (masked, account_id))
    return cur.rowcount == 1


def update_account(conn: sqlite3.Connection, account_id: int, name: str, account_no_masked: str | None,
                   parent_account_id: int | None) -> Account | None:
    """Replace the editable fields. What the account is (kind, bank, owner) stays fixed."""
    name = clean_name(name)
    conn.execute("UPDATE account SET name = ?, account_no_masked = ?, parent_account_id = ? WHERE id = ?",
                 (name, account_no_masked, parent_account_id, account_id))
    return get_account(conn, account_id)


# --- holder name: the own-name alias the user may confirm ---

def suggest_holder_name(conn: sqlite3.Connection, account_id: int, name: str) -> bool:
    """Offer the holder name a statement printed. Only the account's first offer is kept: it returns
    False when the account already has a name (suggested, confirmed or rejected) or does not exist."""
    name = clean_name(" ".join(name.split()))
    cur = conn.execute(
        "UPDATE account SET holder_name = ?, holder_name_status = 'suggested'"
        " WHERE id = ? AND holder_name_status IS NULL", (name, account_id))
    return cur.rowcount == 1


def confirm_holder_name(conn: sqlite3.Connection, account_id: int) -> Account | None:
    """The user accepts the suggestion: save it as a name alias of the self party, as one change.
    None if the account does not exist; NoSuggestion if nothing is waiting; AliasConflict if the name
    already belongs to another party (nothing is changed then)."""
    return _decide(conn, account_id, "confirmed")


def reject_holder_name(conn: sqlite3.Connection, account_id: int) -> Account | None:
    """The user declines it. Remembered, so the name is not suggested again."""
    return _decide(conn, account_id, "rejected")


def _decide(conn: sqlite3.Connection, account_id: int, status: str) -> Account | None:
    conn.execute("BEGIN")
    try:
        account = get_account(conn, account_id)
        if account is not None:
            if account.holder_name is None or account.holder_name_status != "suggested":
                raise NoSuggestion("this account has no own-name suggestion waiting")
            conn.execute("UPDATE account SET holder_name_status = ? WHERE id = ?", (status, account_id))
            if status == "confirmed":
                parties.add_alias(conn, parties.get_self_party(conn).id, "name", account.holder_name, "manual")
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return get_account(conn, account_id)


# --- snapshots ---

def add_snapshot(conn: sqlite3.Connection, account_id: int, snapshot_date: str, balance_paise: int, source: str,
                 import_id: int | None = None) -> bool:
    """Record an observed balance. One per account, date and source: a re-import adds nothing and
    returns False."""
    require_paise(balance_paise, "balance")
    cur = conn.execute(
        "INSERT INTO account_snapshot (account_id, import_id, snapshot_date, balance_paise, source, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
        (account_id, import_id, snapshot_date, balance_paise, source, utc_now()),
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
