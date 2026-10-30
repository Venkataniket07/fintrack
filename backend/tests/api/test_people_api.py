"""/api/people: the persons a row can be given, and the rows of chosen payees to give them. All data is invented."""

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
    assert anon.get("/api/people/link-rows?payee=1").status_code == 401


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


def give(db: sqlite3.Connection, txn: int, payee: int, person: int | None = None, source: str | None = None) -> None:
    db.execute("UPDATE \"transaction\" SET party_id = ?, party_source = 'auto', person_id = ?, person_source = ? WHERE id = ?",
               (payee, person, source, txn))


def test_link_rows_lists_each_row_of_the_chosen_payees_with_its_person(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    a, b, other = add_party(db, "Test Payee A"), add_party(db, "Test Payee B"), add_party(db, "Test Payee C")
    amy = add_party(db, "Amy Test", "person")
    t1 = add_txn(db, acc, date="2026-01-01", amount=1500, narration="UPI-TEST PAYEE A")
    t2 = add_txn(db, acc, "credit", 900, "2026-02-01", balance=1, narration="UPI-TEST PAYEE B")
    t3 = add_txn(db, acc, date="2026-03-01", balance=2)
    give(db, t1, a)
    give(db, t2, b, amy, "link")
    give(db, t3, other)
    body = ok(client.get(f"/api/people/link-rows?payee={a}&payee={b}"))
    assert body == {"items": [
        {"id": t2, "payee_id": b, "payee_name": "Test Payee B", "txn_date": "2026-02-01", "direction": "credit",
         "amount_paise": 900, "narration": "UPI-TEST PAYEE B", "person_id": amy, "person_name": "Amy Test",
         "hand_set": False},
        {"id": t1, "payee_id": a, "payee_name": "Test Payee A", "txn_date": "2026-01-01", "direction": "debit",
         "amount_paise": 1500, "narration": "UPI-TEST PAYEE A", "person_id": None, "person_name": None,
         "hand_set": False},
    ]}


def test_a_row_set_by_hand_is_marked_even_when_the_choice_was_nobody(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    payee, amy = add_party(db, "Test Payee A"), add_party(db, "Amy Test", "person")
    chosen, nobody, free = (add_txn(db, acc, balance=n) for n in range(3))
    give(db, chosen, payee, amy, "manual")
    give(db, nobody, payee, None, "manual")
    give(db, free, payee)
    marks = {r["id"]: r["hand_set"] for r in ok(client.get(f"/api/people/link-rows?payee={payee}"))["items"]}
    assert marks == {chosen: True, nobody: True, free: False}


def test_link_rows_changes_nothing(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    payee = add_party(db, "Test Payee A")
    give(db, add_txn(db, acc), payee)
    before = db.execute('SELECT * FROM "transaction"').fetchall()
    ok(client.get(f"/api/people/link-rows?payee={payee}"))
    assert db.execute('SELECT * FROM "transaction"').fetchall() == before


def test_link_rows_refuses_a_payee_that_is_gone_or_none_at_all(client: TestClient, db: sqlite3.Connection) -> None:
    payee = add_party(db, "Test Payee A")
    r = client.get(f"/api/people/link-rows?payee={payee}&payee={payee + 999}")
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "unknown_payee"
    assert client.get("/api/people/link-rows").status_code == 422
