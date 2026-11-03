""""GET /api/people/{id}/name-suggestions": rows nobody has been given whose cleaned name equals the person's own name or a
name on a row already given to them. It lists and changes nothing; a save (POST /api/people/links) is what links. A row
whose person the user chose is never listed, and two people with one name each get the row as a suggestion. All data is
invented."""

import sqlite3
from typing import Any

from fastapi.testclient import TestClient

from app.repo import transactions as repo
from app.services import counterparties
from tests.repo.conftest import add_account, add_party, add_txn

RAHUL = "UPI-RAHUL SHARMA-rahul.s{n}@testbank-REF{n}-DINNER"
TITLED = "NEFT-MR RAHUL.SHARMA-REF{n}"
INITIAL = "UPI-RAHUL S-someone{n}@testbank-REF{n}-X"
OTHER = "UPI-PRIYA NAIR-priya{n}@testbank-REF{n}-GIFT"


def ok(r: Any, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def row(db: sqlite3.Connection, template: str, n: int, person: int | None = None, source: str | None = None,
        day: int | None = None, resolve: bool = True) -> int:
    acc = db.execute("SELECT id FROM account LIMIT 1").fetchone()
    acc_id = acc[0] if acc else add_account(db)
    t = add_txn(db, acc_id, "debit", 10_000 + n, f"2026-02-{day or n:02d}", balance=1_000_000 + n,
                narration=template.format(n=n))
    if resolve:
        found = repo.get_transaction(db, t)
        assert found is not None
        counterparties.resolve_rows(db, [found])
    if person is not None or source is not None:
        db.execute('UPDATE "transaction" SET person_id = ?, person_source = ? WHERE id = ?', (person, source, t))
    return t


def suggestions(client: TestClient, person: int) -> Any:
    return ok(client.get(f"/api/people/{person}/name-suggestions"))


def ids(body: Any) -> list[int]:
    return [i["id"] for i in body["items"]]


def test_needs_a_session(anon: TestClient) -> None:
    assert anon.get("/api/people/1/name-suggestions").status_code == 401


def test_a_row_with_the_persons_own_name_is_listed_with_its_date_amount_and_narration(
        client: TestClient, db: sqlite3.Connection) -> None:
    rahul = add_party(db, "Rahul Sharma", "person")
    r = row(db, RAHUL, 1)
    row(db, OTHER, 2)
    body = suggestions(client, rahul)
    assert ids(body) == [r]
    (item,) = body["items"]
    assert item["txn_date"] == "2026-02-01" and item["amount_paise"] == 10_001 and item["direction"] == "debit"
    assert item["narration"] == RAHUL.format(n=1)
    assert item["matched"] == "name"
    assert body["total"] == 1


def test_a_name_on_a_row_already_given_to_the_person_matches_too(client: TestClient, db: sqlite3.Connection) -> None:
    friend = add_party(db, "Rahul", "person")  # the person's own name is not the row's name
    given = row(db, RAHUL, 1, person=friend, source="link")
    nameless = row(db, RAHUL, 2)
    body = suggestions(client, friend)
    assert ids(body) == [nameless] and given not in ids(body)
    assert body["items"][0]["matched"] == "linked_row"


def test_case_dots_and_titles_do_not_matter(client: TestClient, db: sqlite3.Connection) -> None:
    rahul = add_party(db, "rahul  SHARMA", "person")
    a, b = row(db, RAHUL, 1), row(db, TITLED, 2)
    assert sorted(ids(suggestions(client, rahul))) == [a, b]


def test_a_looser_fit_such_as_an_initial_is_not_listed(client: TestClient, db: sqlite3.Connection) -> None:
    rahul = add_party(db, "Rahul Sharma", "person")
    row(db, INITIAL, 1)
    assert suggestions(client, rahul)["items"] == []


def test_a_row_whose_person_was_chosen_by_hand_is_not_listed_not_even_when_the_choice_was_nobody(
        client: TestClient, db: sqlite3.Connection) -> None:
    rahul = add_party(db, "Rahul Sharma", "person")
    other = add_party(db, "Priya Nair", "person")
    row(db, RAHUL, 1, person=other, source="manual")
    row(db, RAHUL, 2, person=None, source="manual")
    shown = row(db, RAHUL, 3)
    assert ids(suggestions(client, rahul)) == [shown]


def test_a_row_that_already_has_a_person_from_a_link_is_not_listed(client: TestClient, db: sqlite3.Connection) -> None:
    rahul = add_party(db, "Rahul Sharma", "person")
    other = add_party(db, "Priya Nair", "person")
    row(db, RAHUL, 1, person=other, source="link")
    assert suggestions(client, rahul)["items"] == []


def test_two_people_with_the_same_name_each_get_the_row_and_neither_is_linked(
        client: TestClient, db: sqlite3.Connection) -> None:
    a = add_party(db, "Rahul Sharma", "person")
    b = add_party(db, "Rahul  sharma", "person")
    r = row(db, RAHUL, 1)
    assert ids(suggestions(client, a)) == [r] and ids(suggestions(client, b)) == [r]
    assert db.execute('SELECT person_id, person_source FROM "transaction" WHERE id = ?', (r,)).fetchone() == (None, None)


def test_listing_changes_nothing(client: TestClient, db: sqlite3.Connection) -> None:
    rahul = add_party(db, "Rahul Sharma", "person")
    row(db, RAHUL, 1)
    before = db.execute('SELECT * FROM "transaction" ORDER BY id').fetchall(), db.execute("SELECT * FROM clue_owner").fetchall()
    suggestions(client, rahul)
    after = db.execute('SELECT * FROM "transaction" ORDER BY id').fetchall(), db.execute("SELECT * FROM clue_owner").fetchall()
    assert before == after


def test_a_row_with_no_payee_yet_is_still_found(client: TestClient, db: sqlite3.Connection) -> None:
    rahul = add_party(db, "Rahul Sharma", "person")
    r = row(db, RAHUL, 1, resolve=False)
    (item,) = suggestions(client, rahul)["items"]
    assert item["id"] == r and item["payee_id"] is None and item["payee_name"] is None


def test_newest_first_and_a_page_with_the_total(client: TestClient, db: sqlite3.Connection) -> None:
    rahul = add_party(db, "Rahul Sharma", "person")
    made = [row(db, RAHUL, n) for n in range(1, 6)]
    body = ok(client.get(f"/api/people/{rahul}/name-suggestions", params={"limit": 2}))
    assert ids(body) == [made[4], made[3]]
    assert body["total"] == 5


def test_a_party_that_is_not_a_person_is_refused(client: TestClient, db: sqlite3.Connection) -> None:
    shop = add_party(db, "Test Shop")
    assert client.get(f"/api/people/{shop}/name-suggestions").status_code == 400
    assert client.get("/api/people/9999/name-suggestions").status_code == 400


def test_a_save_links_the_rows_and_they_are_no_longer_suggested(client: TestClient, db: sqlite3.Connection) -> None:
    rahul = add_party(db, "Rahul Sharma", "person")
    a, b = row(db, RAHUL, 1), row(db, RAHUL, 2)
    body = suggestions(client, rahul)
    assert sorted(ids(body)) == [a, b]
    ok(client.post("/api/people/links", json={"person_id": rahul, "txn_ids": [a], "link_future": False}))
    assert ids(suggestions(client, rahul)) == [b]
