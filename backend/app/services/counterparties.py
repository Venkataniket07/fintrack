"""Counterparty resolution: the party a row's money went to or came from, found by alias.

A row's narration gives up to three identities, in trust order: the UPI VPA, the other party's masked account
number, the cleaned name (app/narration.py). The party is the one that owns the first of them; a row that none
of them finds starts a new party, which then owns all three. So one counterparty written as UPI, IMPS and NEFT
rows is one party. The party changes no total; it only says who the row was with.

Two cautions keep the resolver from joining people it cannot tell apart:
- A VPA settles it. A row with a VPA never joins a party that already has a different VPA through its name or
  account number: one name behind two handles stays two parties, and the user merges them.
- The user's own party is found but never grown. Its aliases are the matcher's evidence of what is the user's own
  money, so only the user adds to them.

A row no known payee owns, whose narration is one of the known businesses (backend/entities.yaml), gets that
business's payee, made on first use and kept in `party.entity_key`: one business is one payee however many UPI IDs
it pays from. A UPI ID some payee already owns stays with it, so payees made earlier are never merged by this.

A row's payee is only ever filled where nobody set one (`party_source` NULL), and a row is resolved once. A payee
that is a person (a payee the user merged into one) also gives the row that person, as a link, unless the user
chose a person for the row already; a choice of nobody is never replaced.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from app.entities import active_entities, match_entity
from app.narration import Narration, is_cut_vpa, parse
from app.repo import parties
from app.repo import transactions as repo
from app.repo.db import Connection, transaction
from app.repo.parties import Party
from app.repo.transactions import Transaction
from app.services import imports
from app.services.people import NAME_MAX

log = logging.getLogger(__name__)

NEW_PARTY_KIND = "merchant"  # a statement cannot tell a person from a shop; the user says which
_BUSINESS_KIND = {"merchant": "merchant", "institution": "institution", "exam_body": "institution"}


@dataclass(frozen=True)
class Resolved:
    rows: int  # rows given a party
    created: int  # parties made for them


def find(conn: Connection, n: Narration) -> Party | None:
    """The party that owns the narration's strongest known alias; None when no alias is known. Writes nothing."""
    return parties.find_for_narration(conn, n)


def _business_party(conn: Connection, n: Narration) -> tuple[Party | None, bool]:
    """The payee of the known business the narration belongs to, made if it is the first row of that business, and
    whether it was made. (None, False) when the narration is no known business."""
    match = match_entity(n, active_entities())
    if match is None:
        return None, False
    entity = match.entity
    found = parties.find_party_by_entity_key(conn, entity.key)
    if found is not None:
        return found, False
    return parties.create_party(conn, _BUSINESS_KIND[entity.type], entity.name, entity.key), True


def _attach(conn: Connection, party: Party, keys: Sequence[tuple[str, str]]) -> None:
    """Add the aliases the party does not have. One that belongs to another party stays there."""
    if party.kind == "self":
        return
    for kind, value in keys:
        try:
            parties.add_alias(conn, party.id, kind, value, "auto")
        except parties.AliasConflict:
            pass


def resolve_rows(conn: Connection, rows: Sequence[Transaction]) -> Resolved:
    """Give each row without a party the party its narration names, making parties as needed. All or nothing.
    A row that names no counterparty (an ATM withdrawal, interest) is left as it was."""
    given = created = 0
    with transaction(conn):
        for t in rows:
            n = parse(t.narration)
            keys = parties.narration_keys(n)
            if not keys:
                continue
            party = find(conn, n)
            if party is None:
                party, made = _business_party(conn, n)
                if party is None:
                    party, made = parties.create_party(conn, NEW_PARTY_KIND, (n.name or keys[0][1])[:NAME_MAX]), True
                created += made
            _attach(conn, party, keys)
            given += repo.set_auto_party(conn, t.id, party.id)
            if party.kind == "person":
                repo.set_linked_person(conn, t.id, party.id)
    return Resolved(given, created)


@dataclass(frozen=True)
class Repaired:
    rows: int  # rows taken off a payee that a cut UPI ID had joined them to, and resolved afresh
    created: int  # payees made for them
    aliases: int  # cut UPI IDs removed
    kept: int  # cut UPI IDs the user added by hand, which are left


def repair_cut_vpas(conn: Connection) -> Repaired:
    """Undo what the old narration parser did with `<number>-2@bank`: it kept only `2@bank`, so every person with
    that suffix shared one payee. Rows the resolver gave such a payee, whose narration now reads a different UPI
    ID, are resolved afresh; the cut alias goes once no row needs it. A payee or row the user set is never touched,
    and a second run changes nothing."""
    with transaction(conn):
        cut = [a for a in parties.list_vpa_aliases(conn) if is_cut_vpa(a.value)]
        moved: list[Transaction] = []
        gone = 0
        for a in (c for c in cut if c.source == "auto"):
            rows = repo.auto_rows_of_party(conn, a.party_id)
            stale = [t for t in rows if parse(t.narration).vpa != a.value]
            moved += stale
            if len(stale) == len(rows):
                parties.delete_alias(conn, a.id)
                gone += 1
        for t in moved:
            repo.clear_auto_party(conn, t.id)
        resolved = resolve_rows(conn, sorted(moved, key=lambda t: t.id))
        return Repaired(len(moved), resolved.created, gone, sum(a.source == "manual" for a in cut))


def resolve_import(conn: Connection, import_id: int) -> Resolved:
    return resolve_rows(conn, repo.rows_without_party(conn, import_id))


def backfill(conn: Connection) -> Resolved:
    """The one-off pass for rows imported before this existed. Rows go in id order, as an import's did, so it
    makes the same parties as importing them afresh; a second run changes nothing."""
    return resolve_rows(conn, repo.rows_without_party(conn))


def rows_of(conn: Connection, party: Party, unset: str, include_manual: bool = False) -> list[Transaction]:
    """Rows, in any account, whose narration resolves to `party` and whose `unset` (category or person) was not
    set by hand (or any, with `include_manual`), newest first."""
    found: dict[int, Transaction] = {}
    for a in parties.list_aliases(conn, party.id):
        # an alias is a run of the narration, or for a name its words in order, so the first word narrows the scan
        needle = a.value.split()[0] if a.kind == "name" else a.value
        for r in repo.narration_contains(conn, needle, unset, include_manual):
            if r.id not in found and (p := find(conn, parse(r.narration))) is not None and p.id == party.id:
                found[r.id] = r
    return sorted(found.values(), key=lambda r: (r.txn_date, r.id), reverse=True)


def after_import(conn: Connection, import_id: int) -> bool:
    """Post-import hook. A failure is logged and does not hide the import that triggered it; False says it failed."""
    try:
        resolve_import(conn, import_id)
    except Exception:
        log.exception("counterparty resolver failed after an import")
        return False
    return True


if after_import not in imports.POST_IMPORT_HOOKS:
    imports.POST_IMPORT_HOOKS.append(after_import)
