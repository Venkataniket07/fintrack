"""Renaming and merging parties. A merge is how a missed match is fixed: the source's aliases, rows, UPI IDs and
recurring series go to the target, so later imports of any of its identities land there too. The source is kept,
hidden, with a record of what moved."""

from app.repo import links, parties
from app.repo.db import Connection, transaction
from app.repo.parties import Party, PartyStat
from app.services.people import NAME_MAX


class PartyError(Exception):
    """The message is shown to the user; `code` lets the UI react and `status` is the HTTP status."""
    code = "bad_name"
    status = 400


class BadName(PartyError):
    code = "bad_name"


class UnknownParty(PartyError):
    code = "unknown_party"
    status = 404


class SelfParty(PartyError):
    code = "self_party"


class SameParty(PartyError):
    code = "same_party"


class PersonIntoOther(PartyError):
    code = "person_into_other"


class NameTaken(PartyError):
    code = "name_taken"
    status = 409


class SeriesClash(PartyError):
    code = "series_clash"
    status = 409


class MarkedAsYours(PartyError):
    code = "marked_as_yours"
    status = 409


def listing(conn: Connection, kind: str | None = None) -> list[PartyStat]:
    return parties.party_stats(conn, kind)


def _get(conn: Connection, party_id: int) -> Party:
    p = parties.get_party(conn, party_id)
    if p is None:
        raise UnknownParty("That party no longer exists.")
    return p


def _stat(conn: Connection, party_id: int) -> PartyStat:
    return parties.party_stats(conn, party_id=party_id)[0]


def rename(conn: Connection, party_id: int, name: str) -> PartyStat:
    """A new display name. Aliases are untouched, so what the party is matched by does not change. Two persons
    cannot share a name (any case), because adding a person looks one up by name."""
    p = _get(conn, party_id)
    if p.kind == "self":
        raise SelfParty("Your own name comes from your statements; it is not renamed here.")
    name = " ".join(name.split())
    if not name:
        raise BadName("Type a name.")
    if len(name) > NAME_MAX:
        raise BadName(f"A name can be up to {NAME_MAX} characters.")
    with transaction(conn):
        if p.kind == "person" and parties.find_person_by_name_except(conn, name, party_id) is not None:
            raise NameTaken("Another person has that name. Merge them instead.")
        parties.rename_party(conn, party_id, name)
    return _stat(conn, party_id)


def merge(conn: Connection, source_id: int, target_id: int) -> PartyStat:
    """Move the source's aliases, rows, UPI IDs and recurring series to the target and hide the source. The target
    keeps its own name and kind. The user takes no part (own money is linked through transfers), and a person is not
    folded into a merchant or institution, which would take them off the People list."""
    if source_id == target_id:
        raise SameParty("Choose a different party to merge into.")
    source, target = _get(conn, source_id), _get(conn, target_id)
    if "self" in (source.kind, target.kind):
        raise SelfParty("Your own party is not merged; link your own accounts as transfers instead.")
    if source.kind == "person" and target.kind != "person":
        raise PersonIntoOther("A person can only be merged into another person.")
    with transaction(conn):
        if links.is_marked_mine(conn, source_id) or links.is_marked_mine(conn, target_id):
            raise MarkedAsYours("A payee marked as yours is not merged. Undo the mark first.")
        if parties.series_clash(conn, source_id, target_id):
            raise SeriesClash("Both have the same recurring payment. Dismiss one of them first.")
        parties.move_party(conn, source_id, target_id)
        parties.mark_merged(conn, source_id, target_id)
    return _stat(conn, target_id)
