"""A listed row says `person_suggested` when its popup would suggest a person: the same rule as
`GET /api/people/row-suggestions/{id}`, asked for the whole page at once. It suggests and changes nothing. All data is
invented."""

import sqlite3
from typing import Any

from fastapi.testclient import TestClient

from tests.api.test_name_suggestions import INITIAL, OTHER, RAHUL, TITLED, ok, row
from tests.repo.conftest import add_party


def listed(client: TestClient, **params: str) -> dict[int, dict[str, Any]]:
    return {r["id"]: r for r in ok(client.get("/api/transactions", params=params))["items"]}


def popup(client: TestClient, txn: int) -> bool:
    return bool(ok(client.get(f"/api/people/row-suggestions/{txn}"))["items"])


def test_a_row_with_a_persons_name_says_a_person_is_suggested(client: TestClient, db: sqlite3.Connection) -> None:
    add_party(db, "Rahul Sharma", "person")
    fit, other = row(db, RAHUL, 1), row(db, OTHER, 2)
    rows = listed(client)
    assert rows[fit]["person_suggested"] is True
    assert rows[other]["person_suggested"] is False


def test_a_name_on_a_row_already_given_to_a_person_is_enough(client: TestClient, db: sqlite3.Connection) -> None:
    friend = add_party(db, "Rahul", "person")
    given = row(db, RAHUL, 1, person=friend, source="link")
    fit = row(db, RAHUL, 2)
    rows = listed(client)
    assert rows[fit]["person_suggested"] is True
    assert rows[given]["person_suggested"] is False


def test_a_row_that_has_a_person_or_whose_person_was_chosen_suggests_nobody(client: TestClient,
                                                                          db: sqlite3.Connection) -> None:
    rahul = add_party(db, "Rahul Sharma", "person")
    linked = row(db, RAHUL, 1, person=rahul, source="link")
    nobody = row(db, RAHUL, 2, person=None, source="manual")
    rows = listed(client)
    assert rows[linked]["person_suggested"] is False and rows[nobody]["person_suggested"] is False


def test_a_looser_fit_is_not_a_suggestion(client: TestClient, db: sqlite3.Connection) -> None:
    add_party(db, "Rahul Sharma", "person")
    looser = row(db, INITIAL, 1)
    assert listed(client)[looser]["person_suggested"] is False


def test_it_says_what_the_popup_would_say_for_every_row_of_a_page(client: TestClient, db: sqlite3.Connection) -> None:
    friend = add_party(db, "Rahul", "person")
    add_party(db, "Rahul Sharma", "person")
    ids = [row(db, RAHUL, 1), row(db, TITLED, 2), row(db, INITIAL, 3), row(db, OTHER, 4),
           row(db, RAHUL, 5, person=friend, source="link"), row(db, RAHUL, 6, person=None, source="manual")]
    rows = listed(client)
    assert {i: rows[i]["person_suggested"] for i in ids} == {i: popup(client, i) for i in ids}


def test_a_row_that_names_nobody_suggests_nobody(client: TestClient, db: sqlite3.Connection) -> None:
    add_party(db, "Rahul Sharma", "person")
    plain = row(db, "ATM-CASH WITHDRAWAL-REF{n}", 1)
    assert listed(client)[plain]["person_suggested"] is False


def test_a_changed_row_still_says_it(client: TestClient, db: sqlite3.Connection) -> None:
    add_party(db, "Rahul Sharma", "person")
    fit = row(db, RAHUL, 1)
    edited = ok(client.patch(f"/api/transactions/{fit}", json={"note": "Test note text"}))
    assert edited["person_suggested"] is True
