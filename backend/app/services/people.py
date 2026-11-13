"""The persons a row can be given. A person says who money went to or came from; the category still
says what it was for, so a person changes no total."""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache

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


@lru_cache(maxsize=100_000)  # a pure function of the text, and parsing every given narration is the cost of a page
def _row_name(narration: str) -> str:
    return names.normalise(parse(narration).name or "")


class UnknownRow(PersonError):
    code = "unknown_row"
    status = 404


@dataclass(frozen=True)
class Reason:
    points: int
    text: str


@dataclass(frozen=True)
class PersonFit:
    person_id: int
    name: str
    matched: str  # name: the person's own name; linked_row: a name on a row already given to them
    score: int = 0  # 0 to 100: the points of the reasons added up
    reasons: tuple[Reason, ...] = ()


# What each piece of evidence is worth. They add up to 100 at most: the person's own name 50, the name on rows given
# to them 10 and 4 for each such row up to five, and rows of the same payee given to them 5 each up to four.
_OWN_NAME = 50
_LINKED_BASE, _LINKED_EACH, _LINKED_ROWS = 10, 4, 5
_PAYEE_EACH, _PAYEE_ROWS = 5, 4


@dataclass(frozen=True)
class _Match:
    person_id: int
    name: str
    own_name: bool  # the row's name is the person's own name
    linked_rows: int  # rows given to the person that carry the same cleaned name


def _plural(n: int, one: str, many: str) -> str:
    return one if n == 1 else many


def person_suggestions_for_row(conn: Connection, txn_id: int) -> list[PersonFit]:
    """The people whose name a row carries, by the rule of `name_suggestions` seen from the row: its cleaned name
    equals the person's name or a name on a row given to them. Nothing for a row that has a person or whose person the
    user chose (even "nobody"), or one that names nobody. Two people with one name are both suggested. Each comes with
    a score and the reasons it adds up from, the strongest first. Changes nothing."""
    t = transactions.get_transaction(conn, txn_id)
    if t is None:
        raise UnknownRow("That row no longer exists. Reload the list.")
    matches = _matches(t, {p.id: p for p in parties.list_people(conn)}, _Given(conn))
    given = transactions.rows_of_payee_by_person(conn, t.party_id) if matches and t.party_id is not None else {}
    fits = [_fit(m, given.get(m.person_id, 0)) for m in matches]
    return sorted(fits, key=lambda f: (-f.score, names.normalise(f.name), f.person_id))


def _fit(m: _Match, payee_rows: int) -> PersonFit:
    reasons: list[Reason] = []
    if m.own_name:
        reasons.append(Reason(_OWN_NAME, f"The name on this row is {m.name}'s name."))
    if m.linked_rows:
        points = _LINKED_BASE + _LINKED_EACH * min(m.linked_rows, _LINKED_ROWS)
        reasons.append(Reason(points, f"That name is on {m.linked_rows} {_plural(m.linked_rows, 'row', 'rows')} "
                                      f"you gave to {m.name}."))
    if payee_rows:
        points = _PAYEE_EACH * min(payee_rows, _PAYEE_ROWS)
        reasons.append(Reason(points, f"{payee_rows} other {_plural(payee_rows, 'row', 'rows')} of this payee "
                                      f"{_plural(payee_rows, 'is', 'are')} given to {m.name}."))
    return PersonFit(m.person_id, m.name, "name" if m.own_name else "linked_row", sum(r.points for r in reasons),
                     tuple(reasons))


def rows_with_person_suggestion(conn: Connection, rows: Sequence[Transaction]) -> set[int]:
    """The ids of these rows for which `person_suggestions_for_row` finds someone, asked for the whole page at once:
    the people are read once, and so are the rows given to a person."""
    by_id = {p.id: p for p in parties.list_people(conn)}
    if not by_id:
        return set()
    given = _Given(conn)
    return {t.id for t in rows if _matches(t, by_id, given)}


class _Given:
    """The narrations of the rows given to a person (each with its row count), read once on first use. A page asking
    about many different names used to search the table, and parse the same narrations again, for each one, which
    took 10 s on a page of 100 rows."""

    def __init__(self, conn: Connection) -> None:
        self._conn = conn
        self._rows: list[tuple[int, str, str, int]] | None = None
        self._by_word: dict[str, list[tuple[int, str, int]]] = {}

    def linked_rows(self, word: str, name: str) -> dict[int, int]:
        """How many rows each person was given whose cleaned name is `name`; `word` is its longest word, which a
        narration must contain (any case) to be looked at."""
        if word not in self._by_word:
            if self._rows is None:
                self._rows = [(p, n, n.upper(), c) for p, n, c in transactions.person_narrations(self._conn)]
            upper = word.upper()
            self._by_word[word] = [(p, n, c) for p, n, u, c in self._rows if upper in u]
        linked: dict[int, int] = {}
        for person_id, narration, count in self._by_word[word]:
            if _row_name(narration) == name:
                linked[person_id] = linked.get(person_id, 0) + count
        return linked


def _matches(t: Transaction, by_id: dict[int, Person], given: _Given) -> list[_Match]:
    name = _row_name(t.narration)
    if t.person_id is not None or t.person_source is not None or len(name.replace(" ", "")) < _MIN_NAME:
        return []
    own = {p.id for p in by_id.values() if names.normalise(p.name) == name}
    word = max(name.split(), key=len)
    linked = {i: n for i, n in given.linked_rows(word, name).items() if i in by_id}
    return [_Match(i, by_id[i].name, i in own, linked.get(i, 0)) for i in sorted(own | linked.keys())]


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
