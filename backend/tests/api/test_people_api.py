"""GET and POST /api/people: the persons a row can be given (task R.3). All data is invented."""

import sqlite3
from typing import Any

from fastapi.testclient import TestClient

from tests.repo.conftest import add_account, add_party, add_txn


def ok(r: Any, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def test_needs_a_session(anon: TestClient) -> None:
    assert anon.get("/api/people").status_code == 401
    assert anon.post("/api/people", json={"name": "Test Friend One"}).status_code == 401


def test_no_people_at_first(client: TestClient) -> None:
    assert ok(client.get("/api/people")) == {"items": []}


def test_people_are_listed_by_name_with_their_row_counts(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    zed = add_party(db, "zed Test", "person")
    amy = add_party(db, "Amy Test", "person")
    add_party(db, "Test Merchant One", "merchant")  # not a person
    for n in range(2):
        tid = add_txn(db, acc, date=f"2026-01-0{n + 1}")
        db.execute('UPDATE "transaction" SET party_id = ?, party_source = \'manual\' WHERE id = ?', (amy, tid))
    assert ok(client.get("/api/people")) == {"items": [
        {"id": amy, "name": "Amy Test", "count": 2},
        {"id": zed, "name": "zed Test", "count": 0},
    ]}


def test_create_a_person(client: TestClient) -> None:
    p = ok(client.post("/api/people", json={"name": "  Test Friend One  "}), 201)
    assert (p["name"], p["count"]) == ("Test Friend One", 0)
    assert ok(client.get("/api/people"))["items"] == [p]


def test_the_same_name_in_any_case_returns_the_existing_person(client: TestClient) -> None:
    first = ok(client.post("/api/people", json={"name": "Test Friend One"}), 201)
    again = ok(client.post("/api/people", json={"name": "test  friend one"}), 200)
    assert again == first
    assert len(ok(client.get("/api/people"))["items"]) == 1


def test_a_merchant_of_the_same_name_is_not_a_person(client: TestClient, db: sqlite3.Connection) -> None:
    add_party(db, "Test Friend One", "merchant")
    ok(client.post("/api/people", json={"name": "Test Friend One"}), 201)


def test_a_blank_or_overlong_name_is_refused(client: TestClient) -> None:
    for name in ("", "   ", "n" * 101):
        r = client.post("/api/people", json={"name": name})
        assert r.status_code == 400, name
        assert r.json()["detail"]["code"] == "bad_name"
    assert ok(client.get("/api/people")) == {"items": []}
