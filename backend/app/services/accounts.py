"""Accounts: what the user may create and edit, and the own-name decision."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta

from app.repo import accounts, imports, parties
from app.repo.accounts import Account, NoSuggestion, Snapshot
from app.repo.db import Connection

KINDS = ("savings", "current", "deposit", "cash", "credit_card")
_PARENT_KINDS = ("savings", "current")  # what a deposit can be swept from; keeps chains and cycles out
# An account whose last statement ends more than this many days before the newest statement of any account is
# behind: the user imports one account at a time, so a few days apart is normal.
BEHIND_DAYS = 14


class AccountNotFound(LookupError):
    pass


class InvalidAccount(ValueError):
    """The change breaks an account rule. The message is shown to the user."""


class OwnNameConflict(ValueError):
    """There is no suggestion to decide, or the name already belongs to another party."""


@dataclass(frozen=True)
class Statements:
    """What an account's active, dated statements say together."""
    period_from: str  # the first date any of them covers
    period_to: str  # the last
    balance_check: str  # pass | fail | accepted (the user accepted the breaks) | not_run
    behind: bool  # the last one ends well before the newest statement of any account


@dataclass(frozen=True)
class AccountView:
    account: Account
    snapshot: Snapshot | None  # latest observed balance; never computed
    statements: Statements | None = None  # None: no active statement with dates


def _check(records: list[imports.ImportRecord]) -> str:
    """A failure the user has not accepted wins, then a check that was not run; a pass is every check passing."""
    if any(r.balance_check == "fail" and not r.breaks_accepted for r in records):
        return "fail"
    if any(r.balance_check == "not_run" for r in records):
        return "not_run"
    if any(r.balance_check == "fail" for r in records):
        return "accepted"
    return "pass"


def _statements(conn: Connection) -> dict[int, Statements]:
    by_account: dict[int, list[imports.ImportRecord]] = {}
    for r in imports.list_imports(conn):
        if r.status == "active" and r.period_from and r.period_to:
            by_account.setdefault(r.account_id, []).append(r)
    newest = max((r.period_to for rs in by_account.values() for r in rs if r.period_to), default=None)
    out: dict[int, Statements] = {}
    for account_id, records in by_account.items():
        start = min(r.period_from for r in records if r.period_from)
        end = max(r.period_to for r in records if r.period_to)
        behind = newest is not None and date.fromisoformat(newest) - date.fromisoformat(end) > timedelta(days=BEHIND_DAYS)
        out[account_id] = Statements(start, end, _check(records), behind)
    return out


def _view(conn: Connection, account: Account, statements: Mapping[int, Statements] | None = None) -> AccountView:
    known = _statements(conn) if statements is None else statements
    return AccountView(account, accounts.latest_snapshot(conn, account.id), known.get(account.id))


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
    statements = _statements(conn)
    return [_view(conn, a, statements) for a in accounts.list_accounts(conn)]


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
