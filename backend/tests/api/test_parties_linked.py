"""`GET /api/parties` says, for each payee, which people its rows were given to and how many. Invented data."""

import sqlite3

from fastapi.testclient import TestClient

from app.repo import parties
from tests.api.test_parties_search import give
from tests.repo.conftest import add_account, add_party


def by_name(client: TestClient) -> dict[str, dict]:
    res = client.get("/api/parties")
    assert res.status_code == 200, res.text
    return {p["name"]: p for p in res.json()["items"]}


def test_a_payee_lists_the_people_its_rows_were_given_to_with_the_row_counts(
        client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    shop = add_party(db, "Test Green Grocer")
    ravi = add_party(db, "Test Ravi", kind="person")
    meena = add_party(db, "Test Meena", kind="person")
    for day in (1, 2, 3):
        give(db, acc, shop, "UPI-TEST GREEN GROCER-REF", day)
    db.execute('UPDATE "transaction" SET person_id = ?, person_source = \'manual\' WHERE txn_date <= ?', (ravi, "2026-02-02"))
    db.execute('UPDATE "transaction" SET person_id = ?, person_source = \'manual\' WHERE txn_date = ?', (meena, "2026-02-03"))
    got = by_name(client)
    assert got["Test Green Grocer"]["linked"] == [
        {"person_id": ravi, "name": "Test Ravi", "rows": 2},
        {"person_id": meena, "name": "Test Meena", "rows": 1},
    ]


def test_the_person_with_more_rows_comes_first_and_ties_go_by_name(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    shop = add_party(db, "Test Shop")
    zed = add_party(db, "Test Zed", kind="person")
    abe = add_party(db, "Test Abe", kind="person")
    for day, who in ((1, zed), (2, abe)):
        give(db, acc, shop, "UPI-TEST SHOP-REF", day)
        db.execute('UPDATE "transaction" SET person_id = ?, person_source = \'manual\' WHERE txn_date = ?',
                   (who, f"2026-02-{day:02d}"))
    assert [p["name"] for p in by_name(client)["Test Shop"]["linked"]] == ["Test Abe", "Test Zed"]


def test_a_payee_with_no_rows_given_to_anyone_has_an_empty_list(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    shop = add_party(db, "Test Shop")
    give(db, acc, shop, "UPI-TEST SHOP-REF", 1)
    assert by_name(client)["Test Shop"]["linked"] == []


def test_a_person_whose_own_name_is_the_payee_is_not_listed_as_linked_to_itself(
        client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    friend = add_party(db, "Test Person One", kind="person")
    give(db, acc, friend, "NEFT-TEST SENDER-REF", 1)
    db.execute('UPDATE "transaction" SET person_id = ?, person_source = \'manual\'', (friend,))
    assert by_name(client)["Test Person One"]["linked"] == []


def test_a_search_still_says_who_each_payee_is_linked_to(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    shop = add_party(db, "Test Green Grocer")
    ravi = add_party(db, "Test Ravi", kind="person")
    parties.add_alias(db, shop, "vpa", "greengrocer@testbank", "auto")
    give(db, acc, shop, "UPI-TEST GREEN GROCER-GREENGROCER@TESTBANK-REF", 1)
    db.execute('UPDATE "transaction" SET person_id = ?, person_source = \'manual\'', (ravi,))
    res = client.get("/api/parties", params={"q": "greengrocer@testbank"})
    found = {p["name"]: [x["name"] for x in p["linked"]] for p in res.json()["items"]}
    assert found["Test Green Grocer"] == ["Test Ravi"]


def test_a_rename_answer_carries_the_same_list(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    shop = add_party(db, "Test Shop")
    ravi = add_party(db, "Test Ravi", kind="person")
    give(db, acc, shop, "UPI-TEST SHOP-REF", 1)
    db.execute('UPDATE "transaction" SET person_id = ?, person_source = \'manual\'', (ravi,))
    res = client.patch(f"/api/parties/{shop}", json={"name": "Test Shop Two"})
    assert res.status_code == 200, res.text
    assert res.json()["linked"] == [{"person_id": ravi, "name": "Test Ravi", "rows": 1}]
