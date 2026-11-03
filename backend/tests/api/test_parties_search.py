"""`GET /api/parties?q=` keeps the parties whose name, UPI IDs or the narrations of their rows contain every word typed,
in any case, and works with `kind`. Invented data."""

import sqlite3

from fastapi.testclient import TestClient

from app.repo import parties
from tests.repo.conftest import add_account, add_party, add_txn


def names(client: TestClient, **params: object) -> list[str]:
    res = client.get("/api/parties", params=params)
    assert res.status_code == 200, res.text
    return [p["name"] for p in res.json()["items"]]


def give(db: sqlite3.Connection, acc: int, party: int, narration: str, day: int, column: str = "party_id") -> None:
    tid = add_txn(db, acc, date=f"2026-02-{day:02d}", balance=100_000 + day, narration=narration)
    extra = ", person_source = 'manual'" if column == "person_id" else ""
    db.execute(f'UPDATE "transaction" SET {column} = ?{extra} WHERE id = ?', (party, tid))


def seed(db: sqlite3.Connection) -> None:
    acc = add_account(db)
    shop = add_party(db, "Test Green Grocer")
    other = add_party(db, "Test Hardware")
    friend = add_party(db, "Test Person One", kind="person")
    parties.add_alias(db, shop, "vpa", "greengrocer@testbank", "auto")
    parties.add_alias(db, other, "vpa", "hardware.pay@testbank", "auto")
    give(db, acc, shop, "UPI-TEST GREEN GROCER-GREENGROCER@TESTBANK-REF1-VEGETABLES", 1)
    give(db, acc, other, "UPI-TEST HARDWARE-HARDWARE.PAY@TESTBANK-REF2-PAINT TIN", 2)
    give(db, acc, friend, "NEFT-TEST SENDER-REF3-DINNER SHARE", 3, column="person_id")


def test_no_text_lists_everyone_as_before(client: TestClient, db: sqlite3.Connection) -> None:
    seed(db)
    assert names(client) == ["Self", "Test Green Grocer", "Test Hardware", "Test Person One"]


def test_a_word_is_found_in_the_name(client: TestClient, db: sqlite3.Connection) -> None:
    seed(db)
    assert names(client, q="grocer") == ["Test Green Grocer"]


def test_a_word_is_found_in_a_upi_id(client: TestClient, db: sqlite3.Connection) -> None:
    seed(db)
    assert names(client, q="hardware.pay@") == ["Test Hardware"]
    assert names(client, q="greengrocer@testbank") == ["Test Green Grocer"]


def test_a_word_is_found_in_the_narration_of_a_payees_row(client: TestClient, db: sqlite3.Connection) -> None:
    seed(db)
    assert names(client, q="paint tin") == ["Test Hardware"]
    assert names(client, q="vegetables") == ["Test Green Grocer"]


def test_a_word_is_found_in_the_narration_of_a_persons_row(client: TestClient, db: sqlite3.Connection) -> None:
    seed(db)
    assert names(client, q="dinner") == ["Test Person One"]


def test_every_word_must_match_but_each_may_match_anywhere(client: TestClient, db: sqlite3.Connection) -> None:
    seed(db)
    assert names(client, q="hardware paint") == ["Test Hardware"]  # the name, then the narration
    assert names(client, q="hardware vegetables") == []


def test_case_does_not_matter(client: TestClient, db: sqlite3.Connection) -> None:
    seed(db)
    assert names(client, q="PAINT tIn") == ["Test Hardware"]


def test_wildcards_typed_are_literal(client: TestClient, db: sqlite3.Connection) -> None:
    seed(db)
    assert names(client, q="%") == []
    assert names(client, q="_") == []


def test_it_works_with_a_kind_and_never_lists_a_merged_party(client: TestClient, db: sqlite3.Connection) -> None:
    seed(db)
    assert names(client, q="test", kind="person") == ["Test Person One"]
    db.execute("UPDATE party SET merged_into_id = (SELECT id FROM party WHERE name = 'Test Hardware')"
               " WHERE name = 'Test Green Grocer'")
    assert names(client, q="test") == ["Test Hardware", "Test Person One"]


def test_text_that_is_too_long_is_refused(client: TestClient) -> None:
    assert client.get("/api/parties", params={"q": "x" * 201}).status_code == 422
