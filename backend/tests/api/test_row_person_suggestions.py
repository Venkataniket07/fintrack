"""`GET /api/people/row-suggestions/{id}`: the people whose name a row carries, for the row's popup. The same rule as the
name matches of a person (the cleaned name equals the person's name or a name on their rows), seen from the row. It
suggests and changes nothing. All data is invented."""

import sqlite3
from typing import Any

from fastapi.testclient import TestClient

from tests.api.test_name_suggestions import INITIAL, OTHER, RAHUL, TITLED, ok, row
from tests.repo.conftest import add_party


def ask(client: TestClient, txn: int) -> Any:
    return ok(client.get(f"/api/people/row-suggestions/{txn}"))["items"]


def test_needs_a_session(anon: TestClient) -> None:
    assert anon.get("/api/people/row-suggestions/1").status_code == 401


def test_a_row_with_a_persons_name_suggests_that_person(client: TestClient, db: sqlite3.Connection) -> None:
    rahul = add_party(db, "Rahul Sharma", "person")
    add_party(db, "Priya Nair", "person")
    r = row(db, RAHUL, 1)
    assert ask(client, r) == [{"person_id": rahul, "name": "Rahul Sharma", "matched": "name"}]


def test_a_name_on_a_row_already_given_to_a_person_suggests_that_person(
        client: TestClient, db: sqlite3.Connection) -> None:
    friend = add_party(db, "Rahul", "person")
    row(db, RAHUL, 1, person=friend, source="link")
    r = row(db, RAHUL, 2)
    assert ask(client, r) == [{"person_id": friend, "name": "Rahul", "matched": "linked_row"}]


def test_a_person_matching_both_ways_is_suggested_once_as_their_name(client: TestClient, db: sqlite3.Connection) -> None:
    rahul = add_party(db, "Rahul Sharma", "person")
    row(db, TITLED, 1, person=rahul, source="link")
    r = row(db, RAHUL, 2)
    assert ask(client, r) == [{"person_id": rahul, "name": "Rahul Sharma", "matched": "name"}]


def test_two_people_with_the_same_name_are_both_suggested_and_nothing_is_linked(
        client: TestClient, db: sqlite3.Connection) -> None:
    a = add_party(db, "Rahul Sharma", "person")
    b = add_party(db, "Rahul  sharma", "person")
    r = row(db, RAHUL, 1)
    assert [s["person_id"] for s in ask(client, r)] == [a, b]
    assert db.execute('SELECT person_id, person_source FROM "transaction" WHERE id = ?', (r,)).fetchone() == (None, None)


def test_case_dots_and_titles_do_not_matter(client: TestClient, db: sqlite3.Connection) -> None:
    rahul = add_party(db, "rahul SHARMA", "person")
    assert [s["person_id"] for s in ask(client, row(db, TITLED, 1))] == [rahul]


def test_nothing_is_suggested_for_a_looser_fit_or_another_name(client: TestClient, db: sqlite3.Connection) -> None:
    add_party(db, "Rahul Sharma", "person")
    assert ask(client, row(db, INITIAL, 1)) == []
    assert ask(client, row(db, OTHER, 2)) == []


def test_nothing_is_suggested_for_a_row_that_has_a_person_or_whose_person_was_chosen(
        client: TestClient, db: sqlite3.Connection) -> None:
    rahul = add_party(db, "Rahul Sharma", "person")
    linked = row(db, RAHUL, 1, person=rahul, source="link")
    chosen = row(db, RAHUL, 2, person=None, source="manual")
    assert ask(client, linked) == [] and ask(client, chosen) == []


def test_a_row_that_names_nobody_gets_nothing(client: TestClient, db: sqlite3.Connection) -> None:
    add_party(db, "Rahul Sharma", "person")
    assert ask(client, row(db, "ATM WDL SELF {n}", 1, resolve=False)) == []


def test_an_unknown_row_is_refused(client: TestClient) -> None:
    r = client.get("/api/people/row-suggestions/999")
    assert r.status_code == 404 and r.json()["detail"]["code"] == "unknown_row"
