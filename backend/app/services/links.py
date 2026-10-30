"""Saving a link on the link screen and taking it back. A save gives the ticked rows a person and the UPI IDs on them
that person as owner, and is logged so one Undo clears exactly that. The payee of a row never changes, so a
recurring series is never split. Nothing here runs by itself."""

import logging
from dataclasses import dataclass

from app.narration import parse
from app.repo import links, parties, transactions
from app.repo.db import Connection, transaction
from app.repo.transactions import Transaction
from app.services import counterparties, imports, people
from app.services.people import PersonError

log = logging.getLogger(__name__)


class UnknownRows(PersonError):
    code = "unknown_rows"
    status = 409


class UntickedRows(PersonError):
    """Rows with a UPI ID this save would own were left unticked; `count` says how many."""
    code = "unticked_rows"
    status = 409

    def __init__(self, count: int) -> None:
        super().__init__(f"{count} more rows have this UPI ID and are not ticked. Link future rows with it anyway?")
        self.count = count


class OwnedByOther(PersonError):
    code = "owned_by_other"
    status = 409


class UnknownSave(PersonError):
    code = "unknown_save"
    status = 404


class AlreadyUndone(PersonError):
    code = "already_undone"
    status = 409


@dataclass(frozen=True)
class Saved:
    save_id: int | None  # None when nothing needed changing, so there is nothing to undo
    linked: int  # rows given the person
    already: int  # ticked rows that already had this person from a link
    skipped_hand_set: int  # ticked rows whose person the user chose; never changed
    owners_set: int  # UPI IDs that now belong to the person


@dataclass(frozen=True)
class Undone:
    restored: int
    kept: int  # rows changed since the save, left as they are
    owners_removed: int


def _vpa(t: Transaction) -> str | None:
    n = parse(t.narration)
    return parties.normalise_alias("vpa", n.vpa) if n.vpa else None


def _unticked(conn: Connection, vpa: str, ticked: set[int]) -> int:
    """Rows with this UPI ID that nobody has given a person and that were not ticked. A row linked to someone else or
    chosen by hand is not counted: a later import would not touch it either."""
    return sum(1 for t in transactions.narration_contains(conn, vpa, "person")
               if t.id not in ticked and t.person_source is None and _vpa(t) == vpa)


def save(conn: Connection, person_id: int, txn_ids: list[int], link_future: bool | None = None) -> Saved:
    """Give `person_id` the ticked rows that were not chosen by hand, and own the UPI IDs on them. When rows with a
    UPI ID to be owned are left unticked, `link_future` must say whether to own it anyway (False: link the rows only);
    until it does, UntickedRows is raised and nothing is written. A UPI ID another person owns refuses the save."""
    ticked = set(txn_ids)
    with transaction(conn):
        people.require(conn, person_id)
        found = transactions.get_transactions(conn, txn_ids)
        if len(found) != len(ticked):
            raise UnknownRows("Some of those rows no longer exist. Reload the list.")
        eligible = [t for _, t in sorted(found.items()) if t.person_source != "manual"]
        skipped = len(found) - len(eligible)

        to_own: dict[str, int] = {}
        for t in eligible:
            vpa = _vpa(t)
            if not vpa or vpa in to_own:
                continue
            alias = parties.find_alias(conn, "vpa", vpa)
            if alias is None:
                continue
            owner = links.owner_of(conn, alias.id)
            if owner is None:
                to_own[vpa] = alias.id
            elif owner != person_id:
                other = parties.get_party(conn, owner)
                raise OwnedByOther(f"A UPI ID on these rows already belongs to {other.name if other else 'someone else'}."
                                   " Undo that link first.")
        unticked = sum(_unticked(conn, vpa, ticked) for vpa in to_own)
        if unticked and link_future is None:
            raise UntickedRows(unticked)

        todo = [t for t in eligible if not (t.person_id == person_id and t.person_source == "link")]
        owning = list(to_own.values()) if link_future is not False else []
        already = len(eligible) - len(todo)
        if not todo and not owning:
            return Saved(None, 0, already, skipped, 0)
        save_id = links.create_save(conn, "link", person_id)
        for t in todo:
            transactions.link_person(conn, t.id, person_id)
            links.note_row(conn, save_id, t.id, t.person_id)
        for alias_id in owning:
            links.set_owner(conn, alias_id, person_id, save_id)
        return Saved(save_id, len(todo), already, skipped, len(owning))


def undo(conn: Connection, save_id: int) -> Undone:
    """Clear what one save set: the rows still holding its link go back to the person they had, and the UPI IDs it
    set lose their owner. A row changed since, by hand or by a newer save, stays as it is."""
    with transaction(conn):
        s = links.get_save(conn, save_id)
        if s is None:
            raise UnknownSave("That save is not in the log.")
        if s.undone:
            raise AlreadyUndone("That save was already undone.")
        restored = kept = 0
        for txn_id, previous in links.saved_rows(conn, save_id):
            if links.held_by_later_save(conn, save_id, txn_id):
                links.pass_previous_on(conn, save_id, txn_id, previous)
                kept += 1
            elif transactions.restore_linked_person(conn, txn_id, s.owner_party_id, previous):
                restored += 1
            else:
                kept += 1
        removed = links.remove_owners(conn, save_id)
        links.mark_undone(conn, save_id)
        return Undone(restored, kept, removed)


def link_new_rows(conn: Connection, import_id: int) -> int:
    """Give the rows of an import whose UPI ID has an owner that person, as a link. Only a UPI ID does this: account
    numbers are masked and names are shared, so a row with only those waits for the user. A row anyone has chosen a
    person for is left alone. Returns the rows linked. There is no log entry: undoing the import removes the rows."""
    rows = transactions.rows_without_person(conn, import_id)
    vpas = {t.id: v for t in rows if (v := _vpa(t))}
    owners = links.person_owners(conn, list(vpas.values()))
    with transaction(conn):
        return sum(transactions.set_linked_person(conn, t_id, owners[v]) for t_id, v in vpas.items() if v in owners)


def after_import(conn: Connection, import_id: int) -> None:
    """Post-import hook. A failure is logged and does not hide the import that triggered it."""
    try:
        link_new_rows(conn, import_id)
    except Exception:
        log.exception("linking new rows to people failed after an import")


# A row's UPI ID is found through its payee's alias, so the counterparty hook must run first.
assert counterparties.after_import in imports.POST_IMPORT_HOOKS
if after_import not in imports.POST_IMPORT_HOOKS:
    imports.POST_IMPORT_HOOKS.append(after_import)
