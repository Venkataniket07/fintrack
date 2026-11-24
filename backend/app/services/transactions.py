"""Listing rows, categorising them by hand and finding the rows that look like one, and the
user's note and person on a row. The payee (who the narration names) is found by the resolver and never set here."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date

from app.narration import parse
from app.repo import parties
from app.repo import transactions as repo
from app.repo import transfers
from app.repo.db import Connection, transaction
from app.repo.transactions import Earlier, StaleRows, Transaction, TxnFilter
from app.services import active_rules
from app.services import categories as category_service
from app.services import counterparties, people

_STALE = "The similar rows changed since you looked. Check the list again."
MAX_CANDIDATES = 50
NOTE_MAX = 500  # characters, as the schema allows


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


class NoteTooLong(TransactionError):
    code = "note_too_long"


@dataclass(frozen=True)
class Edit:
    """What the user changed on one row. A field is changed only when its `set_` flag is true, so None can
    clear a note or a person."""
    category_key: str | None = None  # None: the category is left alone
    set_note: bool = False
    note: str | None = None
    set_person: bool = False
    person_id: int | None = None


@dataclass(frozen=True)
class Page:
    items: list[Transaction]
    total: int  # rows matching the filter, not only this page
    limit: int
    offset: int
    amount_paise: int = 0  # the amounts of every matching row added up, not only this page's


@dataclass(frozen=True)
class Similar:
    basis: str | None  # vpa | name; None when the row names no counterparty
    match: str | None  # the VPA or cleaned name the rows share
    items: list[Transaction]  # not set by hand unless asked for, never the row itself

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


def transfer_scores(conn: Connection, link_ids: Sequence[int]) -> dict[int, int]:
    """For these transfer links: the match score of each that has one."""
    return transfers.link_scores(conn, list(link_ids))


def _require_category(conn: Connection, key: str) -> None:
    if active_rules.categories(conn).get(key) is None:
        raise UnknownCategory(f"'{key}' is not one of the categories in use.")


def list_page(conn: Connection, f: TxnFilter, limit: int, offset: int) -> Page:
    if f.date_from is not None and f.date_to is not None and f.date_from > f.date_to:
        raise BadRange("The start date is after the end date.")
    if f.category_key is not None and f.uncategorised:
        raise ConflictingFilters("Choose a category or uncategorised rows, not both.")
    if f.kind is not None:
        cats = active_rules.categories(conn).items
        f = replace(f, left_out_keys=tuple(c.key for c in cats if c.exclude_from_spend),
                    invest_keys=tuple(c.key for c in cats if c.kind == "investment"))
    items, total, amount = repo.query_transactions(conn, f, limit, offset)
    return Page(items, total, limit, offset, amount)


def set_category(conn: Connection, txn_id: int, category_key: str) -> Transaction:
    """The user's choice for one row; a rules reload never replaces it."""
    return edit(conn, txn_id, Edit(category_key=category_key))


def automatic_category(conn: Connection, txn_id: int) -> Transaction:
    """Give the row back to the rules: a category the user chose is replaced by what the rules say now, and a later
    rules run treats the row like any other. A row whose category was not the user's is returned as it is."""
    t = _get(conn, txn_id)
    with transaction(conn):
        category_service.back_to_rules(conn, t, active_rules.current(conn))
    return _get(conn, txn_id)


def _clean_note(note: str | None) -> str | None:
    text = (note or "").strip()
    if len(text) > NOTE_MAX:
        raise NoteTooLong(f"A note can be up to {NOTE_MAX} characters; this one has {len(text)}.")
    return text or None


def edit(conn: Connection, txn_id: int, e: Edit) -> Transaction:
    """The user's category, note and person for one row, all or nothing: every field is checked before any is
    written. A category or a person set here is manual, and a rules reload never replaces either."""
    _get(conn, txn_id)
    if e.category_key is not None:
        _require_category(conn, e.category_key)
    note = _clean_note(e.note) if e.set_note else None
    if e.set_person and e.person_id is not None:
        people.require(conn, e.person_id)
    with transaction(conn):
        if e.category_key is not None:
            repo.set_manual_category(conn, txn_id, e.category_key)
        if e.set_note:
            repo.set_note(conn, txn_id, note)
        if e.set_person:
            repo.set_manual_person(conn, txn_id, e.person_id)
    return _get(conn, txn_id)


def party_names(conn: Connection, rows: Sequence[Transaction]) -> dict[int, str]:
    """party id -> name, for the rows' payees and persons."""
    ids = [i for t in rows for i in (t.party_id, t.person_id) if i is not None]
    return {pid: p.name for pid, p in parties.parties_by_id(conn, ids).items()}


def self_party_id(conn: Connection) -> int:
    return parties.get_self_party(conn).id


def description(t: Transaction, person_name: str | None) -> str:
    """A short line for the list: the person, else the counterparty the narration names, else the cleaned
    narration. The narration itself stays as the bank printed it."""
    n = parse(t.narration)
    return person_name or n.name or n.text or t.narration


def similar(conn: Connection, txn_id: int, unset: str = "category", include_manual: bool = False) -> Similar:
    """Rows with the same counterparty, in any account, whose `unset` (category or person) was not set by hand,
    or with `include_manual` all of them, so the user can change a choice they made earlier.
    A VPA names a counterparty better than a name does, so a row with a VPA is matched by VPA alone; only a
    row without one is matched by its cleaned name. Rows that resolve to the same party (counterparties.py)
    are listed too: the same person written as another format, or merged by the user."""
    t = _get(conn, txn_id)
    n = parse(t.narration)
    if n.vpa is not None:
        vpa = n.vpa
        basis, match = "vpa", vpa
        rows = [r for r in repo.narration_contains(conn, vpa, unset, include_manual) if parse(r.narration).vpa == vpa]
    elif n.name is not None:
        name = n.name
        basis, match = "name", name
        # every word of a cleaned name is a run of the narration, so the first one narrows the scan
        rows = [r for r in repo.narration_contains(conn, name.split()[0], unset, include_manual)
                if parse(r.narration).name == name]
    else:
        return Similar(None, None, [])
    party = counterparties.find(conn, n)
    if party is not None:
        seen = {r.id for r in rows}
        rows = sorted(rows + [r for r in counterparties.rows_of(conn, party, unset, include_manual) if r.id not in seen],
                      key=lambda r: (r.txn_date, r.id), reverse=True)
    return Similar(basis, match, [r for r in rows if r.id != t.id])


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


@dataclass(frozen=True)
class Applied:
    changed: int
    previous: list[Earlier]  # what each changed row held before, for taking the apply back


def _offered(conn: Connection, txn_id: int, unset: str, confirmed: Sequence[int],
             hand_set: Sequence[int]) -> tuple[set[int], set[int]]:
    """The ids to write, once each is checked against the rows the offer shows now: `confirmed` must be rows not set
    by hand, `hand_set` rows the user set by hand and changes on purpose."""
    by_hand = "category_source" if unset == "category" else "person_source"
    shown = similar(conn, txn_id, unset, include_manual=True).items
    manual = {r.id for r in shown if getattr(r, by_hand) == "manual"}
    free = {r.id for r in shown} - manual
    ids, hand = set(confirmed), set(hand_set)
    if not ids <= free or not hand <= manual:
        raise RowsChanged(_STALE)
    return ids, hand


def apply_similar(conn: Connection, txn_id: int, category_key: str, confirmed_ids: Sequence[int],
                  hand_set_ids: Sequence[int] = ()) -> Applied:
    """Categorise the rows the user confirmed from the list `similar` showed. `hand_set_ids` are rows the user had
    categorised by hand and now changes on purpose. Nothing is written unless every confirmed row is still one of
    the similar rows (and each hand-set one still set by hand), so the rows changed are the rows shown."""
    _require_category(conn, category_key)
    ids, hand = _offered(conn, txn_id, "category", confirmed_ids, hand_set_ids)
    with transaction(conn):
        before = repo.category_before(conn, sorted(ids | hand))
        try:
            changed = repo.set_manual_category_many(conn, sorted(ids), category_key, sorted(hand))
        except StaleRows:
            raise RowsChanged(_STALE) from None
    return Applied(changed, before)


def apply_similar_person(conn: Connection, txn_id: int, person_id: int, confirmed_ids: Sequence[int],
                         hand_set_ids: Sequence[int] = ()) -> Applied:
    """Give the person to the rows the user confirmed from the list `similar(..., "person")` showed, and to the
    ones whose person they had chosen by hand and now change on purpose. All or nothing, as for a category."""
    people.require(conn, person_id)
    ids, hand = _offered(conn, txn_id, "person", confirmed_ids, hand_set_ids)
    with transaction(conn):
        before = repo.person_before(conn, sorted(ids | hand))
        try:
            changed = repo.set_manual_person_many(conn, sorted(ids), person_id, sorted(hand))
        except StaleRows:
            raise RowsChanged(_STALE) from None
    return Applied(changed, before)


def undo_apply_category(conn: Connection, category_key: str, rows: Sequence[Earlier]) -> int:
    """Take back an `apply_similar`; rows the user changed since stay as they are. Returns how many went back."""
    return repo.restore_categories(conn, rows, category_key)


def undo_apply_person(conn: Connection, person_id: int, rows: Sequence[Earlier]) -> int:
    """Take back an `apply_similar_person`, the same way."""
    return repo.restore_people(conn, rows, person_id)
