"""The persons a row can be given (task R.3). A person says who money went to or came from; the category still
says what it was for, so a person changes no total."""

from app.repo import parties
from app.repo.db import Connection, transaction
from app.repo.parties import Person

NAME_MAX = 100


class PersonError(Exception):
    """The message is shown to the user; `code` lets the UI react."""
    code = "bad_name"


class BadName(PersonError):
    code = "bad_name"


class UnknownPerson(PersonError):
    code = "unknown_person"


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
