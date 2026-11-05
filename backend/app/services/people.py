"""The persons a row can be given. A person says who money went to or came from; the category still
says what it was for, so a person changes no total."""

from collections.abc import Sequence
from dataclasses import dataclass

from app import names
from app.narration import parse
from app.repo import parties, transactions
from app.repo.db import Connection, transaction
from app.repo.parties import Person
from app.repo.transactions import LinkRow, NameRow, Transaction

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


class UnknownRow(PersonError):
    code = "unknown_row"
    status = 404


@dataclass(frozen=True)
class PersonFit:
    person_id: int
    name: str
    matched: str  # name: the person's own name; linked_row: a name on a row already given to them


def person_suggestions_for_row(conn: Connection, txn_id: int) -> list[PersonFit]:
    """The people whose name a row carries, by the rule of `name_suggestions` seen from the row: its cleaned name
    equals the person's name or a name on a row given to them. Nothing for a row that has a person or whose person the
    user chose (even "nobody"), or one that names nobody. Two people with one name are both suggested. Changes nothing."""
    t = transactions.get_transaction(conn, txn_id)
    if t is None:
        raise UnknownRow("That row no longer exists. Reload the list.")
    return _fits(conn, t, {p.id: p for p in parties.list_people(conn)}, {})


def rows_with_person_suggestion(conn: Connection, rows: Sequence[Transaction]) -> set[int]:
    """The ids of these rows for which `person_suggestions_for_row` finds someone, asked for the whole page at once:
    the people are read once, and the rows given to a person once for each distinct longest word."""
    by_id = {p.id: p for p in parties.list_people(conn)}
    if not by_id:
        return set()
    cache: dict[str, list[tuple[int, str]]] = {}
    return {t.id for t in rows if _fits(conn, t, by_id, cache)}


def _fits(conn: Connection, t: Transaction, by_id: dict[int, Person],
          cache: dict[str, list[tuple[int, str]]]) -> list[PersonFit]:
    name = _row_name(t.narration)
    if t.person_id is not None or t.person_source is not None or len(name.replace(" ", "")) < _MIN_NAME:
        return []
    fits: dict[int, PersonFit] = {p.id: PersonFit(p.id, p.name, "name")
                                  for p in by_id.values() if names.normalise(p.name) == name}
    word = max(name.split(), key=len)
    if word not in cache:
        cache[word] = list(transactions.person_narrations_containing(conn, word))
    for person_id, narration in cache[word]:
        if person_id in by_id and person_id not in fits and _row_name(narration) == name:
            fits[person_id] = PersonFit(person_id, by_id[person_id].name, "linked_row")
    return sorted(fits.values(), key=lambda f: (names.normalise(f.name), f.person_id))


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
