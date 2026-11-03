"""`GET /api/transactions?party_id=` lists the rows whose payee is one party, in either direction and any account,
and works with the other filters. Invented data."""

import sqlite3

from fastapi.testclient import TestClient

from tests.api.test_reports_api import row
from tests.repo.conftest import add_account, add_party


def setup_rows(db: sqlite3.Connection) -> tuple[int, int, dict[str, int]]:
    acc, other = add_account(db), add_account(db, name="Test Other Savings")
    shop, cafe = add_party(db, "Test Shop"), add_party(db, "Test Cafe")
    r = {
        "shop_debit": row(db, acc, "debit", 1_000, "2026-10-02", "groceries"),
        "shop_refund": row(db, other, "credit", 300, "2026-10-04"),
        "cafe": row(db, acc, "debit", 200, "2026-10-03", "groceries"),
        "nobody": row(db, acc, "debit", 500, "2026-10-05"),
    }
    for name, party in (("shop_debit", shop), ("shop_refund", shop), ("cafe", cafe)):
        db.execute('UPDATE "transaction" SET party_id = ? WHERE id = ?', (party, r[name]))
    return shop, cafe, r


def found(client: TestClient, **params: object) -> set[int]:
    res = client.get("/api/transactions", params={"limit": "500", **params})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["total"] == len(body["items"])
    return {t["id"] for t in body["items"]}


def test_party_id_keeps_only_that_payees_rows(client: TestClient, db: sqlite3.Connection) -> None:
    shop, cafe, r = setup_rows(db)
    assert found(client, party_id=shop) == {r["shop_debit"], r["shop_refund"]}
    assert found(client, party_id=cafe) == {r["cafe"]}


def test_party_id_works_with_the_other_filters(client: TestClient, db: sqlite3.Connection) -> None:
    shop, _, r = setup_rows(db)
    assert found(client, party_id=shop, direction="credit") == {r["shop_refund"]}
    assert found(client, party_id=shop, date_to="2026-10-03") == {r["shop_debit"]}


def test_a_party_with_no_rows_gives_an_empty_page(client: TestClient, db: sqlite3.Connection) -> None:
    setup_rows(db)
    assert found(client, party_id=9_999) == set()


def test_a_bad_party_id_is_refused(client: TestClient) -> None:
    assert client.get("/api/transactions", params={"party_id": "x"}).status_code == 422
