"""Listing rows, categorising them by hand and finding the rows that look like one (tasks 7.1, 7.2)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from app.categorize import active_categories
from app.narration import parse
from app.repo import transactions as repo
from app.repo import transfers
from app.repo.db import Connection
from app.repo.transactions import StaleRows, Transaction, TxnFilter

_STALE = "The similar rows changed since you looked. Check the list again."
MAX_CANDIDATES = 50


class TransactionError(Exception):
    """The message is shown to the user; `code` lets the UI react."""
    code = "transaction_not_found"


class TransactionNotFound(TransactionError):
    code = "transaction_not_found"


class UnknownCategory(TransactionError):
    code = "unknown_category"


class BadRange(TransactionError):
    code = "bad_range"


class ConflictingFilters(TransactionError):
    code = "conflicting_filters"


class RowsChanged(TransactionError):
    code = "rows_changed"


@dataclass(frozen=True)
class Page:
    items: list[Transaction]
    total: int  # rows matching the filter, not only this page
    limit: int
    offset: int


@dataclass(frozen=True)
class Similar:
    basis: str | None  # vpa | name; None when the row names no counterparty
    match: str | None  # the VPA or cleaned name the rows share
    items: list[Transaction]  # not categorised by hand, never the row itself

    @property
    def count(self) -> int:
        return len(self.items)


def _get(conn: Connection, txn_id: int) -> Transaction:
    t = repo.get_transaction(conn, txn_id)
    if t is None:
        raise TransactionNotFound("That transaction no longer exists.")
    return t


def transfer_marks(conn: Connection, txn_ids: Sequence[int]) -> dict[int, tuple[int, str]]:
    """For rows in a suggested or confirmed transfer: (link id, status)."""
    return transfers.live_links(conn, txn_ids)


def _require_category(key: str) -> None:
    if active_categories().get(key) is None:
        raise UnknownCategory(f"'{key}' is not a category in categories.yaml.")


def list_page(conn: Connection, f: TxnFilter, limit: int, offset: int) -> Page:
    if f.date_from is not None and f.date_to is not None and f.date_from > f.date_to:
        raise BadRange("The start date is after the end date.")
    if f.category_key is not None and f.uncategorised:
        raise ConflictingFilters("Choose a category or uncategorised rows, not both.")
    items, total = repo.query_transactions(conn, f, limit, offset)
    return Page(items, total, limit, offset)


def set_category(conn: Connection, txn_id: int, category_key: str) -> Transaction:
    """The user's choice for one row; a rules reload never replaces it."""
    _require_category(category_key)
    if not repo.set_manual_category(conn, txn_id, category_key):
        raise TransactionNotFound("That transaction no longer exists.")
    return _get(conn, txn_id)


def similar(conn: Connection, txn_id: int) -> Similar:
    """Rows with the same counterparty, in any account, that were not categorised by hand. A VPA names a
    counterparty better than a name does, so a row with a VPA is matched by VPA alone; only a row without
    one is matched by its cleaned name."""
    t = _get(conn, txn_id)
    n = parse(t.narration)
    if n.vpa is not None:
        vpa = n.vpa
        rows = [r for r in repo.narration_contains(conn, vpa) if parse(r.narration).vpa == vpa]
        return Similar("vpa", vpa, [r for r in rows if r.id != t.id])
    if n.name is not None:
        name = n.name
        # every word of a cleaned name is a run of the narration, so the first one narrows the scan
        rows = [r for r in repo.narration_contains(conn, name.split()[0]) if parse(r.narration).name == name]
        return Similar("name", name, [r for r in rows if r.id != t.id])
    return Similar(None, None, [])


@dataclass(frozen=True)
class Candidates:
    items: list[Transaction]  # nearest in date first, at most MAX_CANDIDATES
    count: int  # how many rows could pair, in all


def link_candidates(conn: Connection, txn_id: int) -> Candidates:
    """The rows the user could link `txn_id` to by hand, nearest date first. Only a suggestion of what fits:
    nothing is linked until the user picks one."""
    t = _get(conn, txn_id)
    day = date.fromisoformat(t.txn_date)
    rows = sorted(repo.link_candidates(conn, t), key=lambda r: (abs((date.fromisoformat(r.txn_date) - day).days), r.id))
    return Candidates(rows[:MAX_CANDIDATES], len(rows))


def apply_similar(conn: Connection, txn_id: int, category_key: str, confirmed_ids: Sequence[int]) -> int:
    """Categorise the rows the user confirmed from the list `similar` showed; returns how many changed.
    Nothing is written unless every confirmed row is still one of the similar rows, so the rows changed
    are the rows shown."""
    _require_category(category_key)
    ids = set(confirmed_ids)
    if not ids <= {r.id for r in similar(conn, txn_id).items}:
        raise RowsChanged(_STALE)
    try:
        return repo.set_manual_category_many(conn, sorted(ids), category_key)
    except StaleRows:
        raise RowsChanged(_STALE) from None
