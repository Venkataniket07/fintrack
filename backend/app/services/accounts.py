"""Accounts: what the user may create and edit, and the own-name decision."""

from collections.abc import Mapping
from dataclasses import dataclass

from app.repo import accounts, parties
from app.repo.accounts import Account, NoSuggestion, Snapshot
from app.repo.db import Connection

KINDS = ("savings", "current", "deposit", "cash", "credit_card")
_PARENT_KINDS = ("savings", "current")  # what a deposit can be swept from; keeps chains and cycles out


class AccountNotFound(LookupError):
    pass


class InvalidAccount(ValueError):
    """The change breaks an account rule. The message is shown to the user."""


class OwnNameConflict(ValueError):
    """There is no suggestion to decide, or the name already belongs to another party."""


@dataclass(frozen=True)
class AccountView:
    account: Account
    snapshot: Snapshot | None  # latest observed balance; never computed


def _view(conn: Connection, account: Account) -> AccountView:
    return AccountView(account, accounts.latest_snapshot(conn, account.id))


def _found(account: Account | None) -> Account:
    if account is None:
        raise AccountNotFound("account not found")
    return account


def _tidy(text: str | None) -> str | None:
    text = " ".join(text.split()) if text else ""
    return text or None


def _check_parent(conn: Connection, kind: str, parent_id: int | None) -> None:
    if parent_id is None:
        return
    if kind != "deposit":
        raise InvalidAccount("only a deposit account can have a parent account")
    parent = accounts.get_account(conn, parent_id)
    if parent is None:
        raise InvalidAccount("parent account not found")
    if parent.kind not in _PARENT_KINDS:
        raise InvalidAccount("the parent of a deposit must be a savings or current account")


def list_accounts(conn: Connection) -> list[AccountView]:
    return [_view(conn, a) for a in accounts.list_accounts(conn)]


def create_account(conn: Connection, kind: str, name: str, bank: str | None, account_no_masked: str | None,
                   parent_account_id: int | None) -> AccountView:
    if kind not in KINDS:
        raise InvalidAccount(f"unknown kind '{kind}'")
    bank = _tidy(bank)
    if kind == "cash" and bank is not None:
        raise InvalidAccount("a cash account has no bank")
    _check_parent(conn, kind, parent_account_id)
    owner = parties.get_self_party(conn)
    try:
        created = accounts.create_account(conn, owner.id, kind, name, bank, _tidy(account_no_masked),
                                          parent_account_id)
    except ValueError as e:  # a blank name
        raise InvalidAccount(str(e)) from e
    return _view(conn, created)


def update_account(conn: Connection, account_id: int, changes: Mapping[str, object]) -> AccountView:
    """Apply the fields present in `changes` (name, account_no_masked, parent_account_id); the rest stay."""
    current = _found(accounts.get_account(conn, account_id))
    name = changes.get("name", current.name)
    masked = changes.get("account_no_masked", current.account_no_masked)
    parent = changes.get("parent_account_id", current.parent_account_id)
    if not isinstance(name, str) or not (masked is None or isinstance(masked, str)):
        raise InvalidAccount("name and account number must be text")
    if not (parent is None or (isinstance(parent, int) and not isinstance(parent, bool))):
        raise InvalidAccount("parent account must be an account id")
    _check_parent(conn, current.kind, parent)
    try:
        updated = accounts.update_account(conn, account_id, name, _tidy(masked), parent)
    except ValueError as e:  # a blank name
        raise InvalidAccount(str(e)) from e
    return _view(conn, _found(updated))


def confirm_own_name(conn: Connection, account_id: int) -> AccountView:
    """Save the suggested holder name as the user's own-name alias. Only this call saves it."""
    try:
        return _view(conn, _found(accounts.confirm_holder_name(conn, account_id)))
    except (NoSuggestion, parties.AliasConflict) as e:
        raise OwnNameConflict(str(e)) from e


def reject_own_name(conn: Connection, account_id: int) -> AccountView:
    try:
        return _view(conn, _found(accounts.reject_holder_name(conn, account_id)))
    except NoSuggestion as e:
        raise OwnNameConflict(str(e)) from e
