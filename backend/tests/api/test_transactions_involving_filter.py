"""`GET /api/transactions?involving_id=` lists the rows that name one party as their payee or as their person, which
is what the party's row count adds up, and works with the other filters. Invented data."""

import sqlite3

from fastapi.testclient import TestClient

from tests.api.test_reports_api import row
from tests.repo.conftest import add_account, add_party


def setup_rows(db: sqlite3.Connection) -> tuple[int, int, dict[str, int]]:
    acc = add_account(db)
    asha, ravi = add_party(db, "Test Asha", kind="person"), add_party(db, "Test Ravi", kind="person")
    shop = add_party(db, "Test Shop")
    r = {
        "given_debit": row(db, acc, "debit", 1_000, "2026-10-02", "groceries"),
        "given_credit": row(db, acc, "credit", 300, "2026-10-04"),
        "as_payee": row(db, acc, "debit", 400, "2026-10-06"),
        "both": row(db, acc, "debit", 100, "2026-10-07"),
        "ravi": row(db, acc, "debit", 200, "2026-10-03"),
        "shop_only": row(db, acc, "debit", 500, "2026-10-05"),
    }
    for name, person in (("given_debit", asha), ("given_credit", asha), ("both", asha), ("ravi", ravi)):
        db.execute("UPDATE \"transaction\" SET person_id = ?, person_source = 'manual' WHERE id = ?", (person, r[name]))
    for name, payee in (("given_debit", shop), ("shop_only", shop), ("as_payee", asha), ("both", asha)):
        db.execute('UPDATE "transaction" SET party_id = ? WHERE id = ?', (payee, r[name]))
    return asha, shop, r


def found(client: TestClient, **params: object) -> set[int]:
    res = client.get("/api/transactions", params={"limit": "500", **params})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["total"] == len(body["items"])
    return {t["id"] for t in body["items"]}


def test_rows_given_to_a_person_and_rows_with_that_payee_are_both_found(client: TestClient, db: sqlite3.Connection) -> None:
    asha, _, r = setup_rows(db)
    assert found(client, involving_id=asha) == {r["given_debit"], r["given_credit"], r["as_payee"], r["both"]}


def test_a_row_with_the_party_as_payee_and_person_is_listed_once(client: TestClient, db: sqlite3.Connection) -> None:
    asha, _, r = setup_rows(db)
    res = client.get("/api/transactions", params={"involving_id": asha, "limit": "500"}).json()
    assert [t["id"] for t in res["items"]].count(r["both"]) == 1


def test_a_payee_finds_its_own_rows(client: TestClient, db: sqlite3.Connection) -> None:
    _, shop, r = setup_rows(db)
    assert found(client, involving_id=shop) == {r["given_debit"], r["shop_only"]}


def test_the_total_is_the_partys_row_count(client: TestClient, db: sqlite3.Connection) -> None:
    asha, _, _ = setup_rows(db)
    counted = next(p["count"] for p in client.get("/api/parties").json()["items"] if p["id"] == asha)
    assert client.get("/api/transactions", params={"involving_id": asha}).json()["total"] == counted


def test_involving_id_works_with_the_other_filters(client: TestClient, db: sqlite3.Connection) -> None:
    asha, _, r = setup_rows(db)
    assert found(client, involving_id=asha, direction="credit") == {r["given_credit"]}
    assert found(client, involving_id=asha, date_to="2026-10-03") == {r["given_debit"]}


def test_a_party_with_no_rows_gives_an_empty_page(client: TestClient, db: sqlite3.Connection) -> None:
    setup_rows(db)
    assert found(client, involving_id=9_999) == set()


def test_a_bad_id_is_refused(client: TestClient) -> None:
    assert client.get("/api/transactions", params={"involving_id": "x"}).status_code == 422
