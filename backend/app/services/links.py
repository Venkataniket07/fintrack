"""Saving a link on the link screen and taking it back. A save gives the ticked rows a person and the UPI IDs on them
that person as owner, and is logged so one Undo clears exactly that. The payee of a row never changes, so a
recurring series is never split. Nothing here runs by itself."""

import logging
from collections.abc import Iterable
from dataclasses import dataclass

from app.narration import parse
from app.repo import links, parties, transactions
from app.repo.db import Connection, transaction
from app.repo.transactions import Transaction
from app.services import counterparties, imports, people
from app.services.people import PersonError, UnknownPayee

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


class NotAPayee(PersonError):
    code = "not_a_payee"


class AlreadyYours(PersonError):
    code = "already_yours"
    status = 409


@dataclass(frozen=True)
class Marked:
    save_id: int
    linked: int  # rows now shown as yours
    skipped_hand_set: int  # rows whose person the user chose; never changed
    owners_set: int  # UPI IDs that are now yours


@dataclass(frozen=True)
class MarkedPayee:
    payee_id: int
    payee_name: str
    save_id: int  # undo it like any save
    saved_at: str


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
    return _vpa_of(t.narration)


def _vpa_of(narration: str) -> str | None:
    n = parse(narration)
    return parties.normalise_alias("vpa", n.vpa) if n.vpa else None


_FEW_IDS = 20  # up to this many, one indexed-by-text lookup each is cheaper than reading every narration with an "@"


def _unticked(conn: Connection, vpas: Iterable[str], ticked: set[int]) -> int:
    """Rows with one of these UPI IDs that nobody has given a person and that were not ticked. A row linked to someone
    else or chosen by hand is not counted: a later import would not touch it either. A few IDs are looked up one by
    one; many are counted in one pass over the rows, since a lookup per ID took over a minute at 500 IDs."""
    wanted = set(vpas)
    if len(wanted) <= _FEW_IDS:
        return sum(1 for vpa in wanted for t in transactions.narration_contains(conn, vpa, "person")
                   if t.id not in ticked and t.person_source is None and _vpa(t) == vpa)
    return sum(1 for txn_id, narration in transactions.narrations_without_person(conn, "@")
               if txn_id not in ticked and _vpa_of(narration) in wanted)


def save(conn: Connection, person_id: int, txn_ids: list[int], link_future: bool | None = None) -> Saved:
    """Give `person_id` the ticked rows that were not chosen by hand, and own the UPI IDs on them; one another person
    owns is taken over, and that save's Undo gives it back. When rows with a UPI ID to be owned are left unticked,
    `link_future` must say whether to own it anyway (False: link the rows only); until it does, UntickedRows is
    raised and nothing is written. A UPI ID the user owns refuses the save."""
    ticked = set(txn_ids)
    with transaction(conn):
        people.require(conn, person_id)
        found = transactions.get_transactions(conn, txn_ids)
        if len(found) != len(ticked):
            raise UnknownRows("Some of those rows no longer exist. Reload the list.")
        eligible = [t for _, t in sorted(found.items()) if t.person_source != "manual"]
        skipped = len(found) - len(eligible)

        to_own: dict[str, int] = {}
        taking: set[str] = set()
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
                if other is None or other.kind != "person":
                    raise OwnedByOther("A UPI ID on these rows is marked as yours. Undo that mark first.")
                to_own[vpa] = alias.id
                taking.add(vpa)
        unticked = _unticked(conn, to_own, ticked)
        if unticked and link_future is None:
            raise UntickedRows(unticked)

        todo = [t for t in eligible if not (t.person_id == person_id and t.person_source == "link")]
        owning = {v: a for v, a in to_own.items() if link_future is not False}
        already = len(eligible) - len(todo)
        if not todo and not owning:
            return Saved(None, 0, already, skipped, 0)
        save_id = links.create_save(conn, "link", person_id)
        for t in todo:
            transactions.link_person(conn, t.id, person_id)
            links.note_row(conn, save_id, t.id, t.person_id)
        for vpa, alias_id in owning.items():
            (links.take_over if vpa in taking else links.set_owner)(conn, alias_id, person_id, save_id)
        return Saved(save_id, len(todo), already, skipped, len(owning))


def mark_mine(conn: Connection, payee_id: int) -> Marked:
    """Say a payee is the user's own: its UPI IDs become the user's and its rows show "You". The payee stays what it
    is, so totals and recurring series do not move; the list of payees stops showing it until the mark is undone,
    which is the same Undo as for a link. A UPI ID a person owns refuses the mark and nothing is written."""
    with transaction(conn):
        payee = parties.get_party(conn, payee_id)
        if payee is None:
            raise UnknownPayee("That payee no longer exists. Reload the list.")
        if payee.kind in ("self", "person"):
            raise NotAPayee("Only a shop, a bank or another payee can be marked as yours.")
        if links.is_marked_mine(conn, payee_id):
            raise AlreadyYours("That payee is already marked as yours.")
        me = parties.get_self_party(conn).id

        to_own: list[int] = []
        for alias in parties.list_aliases(conn, payee_id):
            if alias.kind != "vpa":
                continue
            owner = links.owner_of(conn, alias.id)
            if owner is None:
                to_own.append(alias.id)
            elif owner != me:
                other = parties.get_party(conn, owner)
                raise OwnedByOther(f"A UPI ID of this payee already belongs to {other.name if other else 'someone else'}."
                                   " Undo that link first.")

        rows = transactions.link_rows(conn, [payee_id])
        todo = [r for r in rows if r.person_source != "manual" and not (r.person_id == me and r.person_source == "link")]
        save_id = links.create_save(conn, "mine", me, payee_id)
        for r in todo:
            transactions.link_person(conn, r.id, me)
            links.note_row(conn, save_id, r.id, r.person_id)
        for alias_id in to_own:
            links.set_owner(conn, alias_id, me, save_id)
        return Marked(save_id, len(todo), sum(1 for r in rows if r.person_source == "manual"), len(to_own))


def marked_mine(conn: Connection) -> list[MarkedPayee]:
    """The payees the user marked as their own and has not taken back, newest first. A payee merged since shows under
    the one it became."""
    out: list[MarkedPayee] = []
    for payee_id, save_id, saved_at in links.marked_mine(conn):
        payee = parties.get_party(conn, parties.resolve(conn, payee_id))
        if payee is not None:
            out.append(MarkedPayee(payee.id, payee.name, save_id, saved_at))
    return out


@dataclass(frozen=True)
class Recent:
    kind: str  # link | merge
    id: int  # undo it with the save (link) or the merge (merge)
    at: str
    name: str  # the person the rows went to, or the payee the other was merged into
    source: str | None  # merge: the payee that was merged away
    payees: tuple[str, ...]  # link: the payees whose rows were given
    rows: int
    upi_ids: int  # link: UPI IDs now the person's
    names: int  # merge: names moved


def recent(conn: Connection, limit: int = 20) -> list[Recent]:
    """The links and merges the user can still undo, newest first. Each is named by who it is now: a person or payee
    merged since shows under the one it became."""
    def now_named(party_id: int) -> str:
        p = parties.get_party(conn, parties.resolve(conn, party_id))
        return p.name if p is not None else "(removed)"

    found = [Recent("link", r.id, r.at, now_named(r.person_id), None, r.payees, r.rows, r.upi_ids, 0)
             for r in links.recent_links(conn, limit)]
    found += [Recent("merge", m.id, m.at, now_named(m.target_id), m.source_name, (), m.rows, 0, m.names)
              for m in parties.recent_merges(conn, limit)]
    return sorted(found, key=lambda r: r.at, reverse=True)[:limit]


def own_vpa(conn: Connection, alias_id: int) -> int:
    """Make a UPI ID the user's own, because they said it is. A payee that holds the ID keeps it and its rows. An ID
    anyone owns already, a person or the user, refuses and nothing is written. Returns the save to undo; it is a
    'mine' save with no payee, so no payee leaves the list."""
    with transaction(conn):
        me = parties.get_self_party(conn).id
        owner = links.owner_of(conn, alias_id)
        if owner == me:
            raise AlreadyYours("That UPI ID is already marked as yours.")
        if owner is not None:
            raise OwnedByOther("That UPI ID belongs to someone else. Undo that link first.")
        save_id = links.create_save(conn, "mine", me)
        links.set_owner(conn, alias_id, me, save_id)
        return save_id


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
        # A person merged since the save holds its rows under the person it was merged into.
        owner = parties.resolve(conn, s.owner_party_id)
        for txn_id, previous in links.saved_rows(conn, save_id):
            if previous is not None:
                previous = parties.resolve(conn, previous)
            if links.held_by_later_save(conn, save_id, txn_id):
                links.pass_previous_on(conn, save_id, txn_id, previous)
                kept += 1
            elif transactions.restore_linked_person(conn, txn_id, owner, previous):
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


def after_import(conn: Connection, import_id: int) -> bool:
    """Post-import hook. A failure is logged and does not hide the import that triggered it; False says it failed."""
    try:
        link_new_rows(conn, import_id)
    except Exception:
        log.exception("linking new rows to people failed after an import")
        return False
    return True


# A row's UPI ID is found through its payee's alias, so the counterparty hook must run first.
assert counterparties.after_import in imports.POST_IMPORT_HOOKS
if after_import not in imports.POST_IMPORT_HOOKS:
    imports.POST_IMPORT_HOOKS.append(after_import)
