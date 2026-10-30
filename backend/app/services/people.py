"""The persons a row can be given. A person says who money went to or came from; the category still
says what it was for, so a person changes no total."""

from dataclasses import dataclass

from app.repo import parties, transactions
from app.repo.db import Connection, transaction
from app.repo.parties import Person
from app.repo.transactions import LinkRow

NAME_MAX = 100


class PersonError(Exception):
    """The message is shown to the user; `code` lets the UI react and `status` is the HTTP status."""
    code = "bad_name"
    status = 400


class BadName(PersonError):
    code = "bad_name"


class UnknownPerson(PersonError):
    code = "unknown_person"


class UnknownPayee(PersonError):
    code = "unknown_payee"
    status = 404


@dataclass(frozen=True)
class RowToTick:
    row: LinkRow
    hand_set: bool  # the user chose this row's person (or chose nobody), so a save skips it


def people(conn: Connection) -> list[Person]:
    return parties.list_people(conn)


def add(conn: Connection, name: str) -> tuple[Person, bool]:
    """The person called `name` (spaces squeezed, any case), created when there is none. True when created."""
    name = " ".join(name.split())
    if not name:
        raise BadName("Type the person's name.")
    if len(name) > NAME_MAX:
        raise BadName(f"A name can be up to {NAME_MAX} characters.")
    with transaction(conn):
        found = parties.find_person_by_name(conn, name)
        if found is not None:
            return found, False
        p = parties.create_party(conn, "person", name)
    return Person(p.id, p.name, 0), True


def require(conn: Connection, party_id: int) -> None:
    """Refuses an id that is not a person: a merchant, the user, or nothing."""
    p = parties.get_party(conn, party_id)
    if p is None or p.kind != "person":
        raise UnknownPerson("That person no longer exists. Choose another or add them again.")


def rows_to_tick(conn: Connection, payee_ids: list[int]) -> list[RowToTick]:
    """The rows of the chosen payees for the link screen. Nothing is changed. A payee that no longer exists is
    refused so the screen does not show a shorter list than the one asked for."""
    if len(parties.parties_by_id(conn, payee_ids)) != len(set(payee_ids)):
        raise UnknownPayee("One of those payees no longer exists. Reload the list.")
    return [RowToTick(r, r.person_source == "manual") for r in transactions.link_rows(conn, payee_ids)]
