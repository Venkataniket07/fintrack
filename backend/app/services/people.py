"""The persons a row can be given. A person says who money went to or came from; the category still
says what it was for, so a person changes no total."""

from dataclasses import dataclass

from app import names
from app.narration import parse
from app.repo import parties, transactions
from app.repo.db import Connection, transaction
from app.repo.parties import Person
from app.repo.transactions import LinkRow, NameRow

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


@dataclass(frozen=True)
class NameSuggestion:
    row: NameRow
    matched: str  # name: the person's own name; linked_row: a name on a row already given to them


@dataclass(frozen=True)
class NameSuggestions:
    items: list[NameSuggestion]  # one page, newest first
    total: int


_MIN_NAME = 4  # letters; a shorter name is too common to suggest on


def _row_name(narration: str) -> str:
    return names.normalise(parse(narration).name or "")


def name_suggestions(conn: Connection, person_id: int, limit: int = 50, offset: int = 0) -> NameSuggestions:
    """Rows nobody has been given whose name, cleaned (case, spaces, dots, titles), equals the person's own name or a
    name on a row already given to them. A looser fit (an initial, a typo) is not listed. Rows whose person the user
    chose, even "nobody", are never listed. Another person with the same name gets the same rows; nothing is linked
    here, a save does that."""
    require(conn, person_id)
    person = parties.get_party(conn, person_id)
    assert person is not None
    wanted: dict[str, str] = {}
    for narration in transactions.narrations_of_person(conn, person_id):
        wanted.setdefault(_row_name(narration), "linked_row")
    wanted[names.normalise(person.name)] = "name"
    wanted = {n: how for n, how in wanted.items() if len(n.replace(" ", "")) >= _MIN_NAME}

    # One coarse search for each distinct longest word, so the rows are read once per word and not once per name.
    found: dict[int, NameSuggestion] = {}
    for word in sorted({max(n.split(), key=len) for n in wanted}):
        for row in transactions.unassigned_rows_containing(conn, word):
            how = wanted.get(_row_name(row.narration))
            if how is not None:
                found.setdefault(row.id, NameSuggestion(row, how))
    ordered = sorted(found.values(), key=lambda s: (s.row.txn_date, s.row.id), reverse=True)
    return NameSuggestions(ordered[offset:offset + limit], len(ordered))


def rows_to_tick(conn: Connection, payee_ids: list[int]) -> list[RowToTick]:
    """The rows of the chosen payees for the link screen. Nothing is changed. A payee that no longer exists is
    refused so the screen does not show a shorter list than the one asked for."""
    if len(parties.parties_by_id(conn, payee_ids)) != len(set(payee_ids)):
        raise UnknownPayee("One of those payees no longer exists. Reload the list.")
    return [RowToTick(r, r.person_source == "manual") for r in transactions.link_rows(conn, payee_ids)]
