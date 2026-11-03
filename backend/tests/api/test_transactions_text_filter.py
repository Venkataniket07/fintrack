"""`GET /api/transactions?q=` keeps the rows whose payee name, person name, note or narration contains every word
typed, in any case, and works with the other filters. Invented data."""

import sqlite3

from fastapi.testclient import TestClient

from tests.repo.conftest import add_account, add_party, add_txn


def found(client: TestClient, **params: object) -> set[int]:
    res = client.get("/api/transactions", params={"limit": "500", **params})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["total"] == len(body["items"])
    return {t["id"] for t in body["items"]}


def seed(db: sqlite3.Connection) -> dict[str, int]:
    acc = add_account(db)
    shop = add_party(db, "Test Green Grocer")
    friend = add_party(db, "Test Person One", kind="person")
    r = {
        "by_payee": add_txn(db, acc, "debit", 1_000, "2026-10-02", narration="UPI-TEST ONE-REF1"),
        "by_person": add_txn(db, acc, "debit", 2_000, "2026-10-03", narration="UPI-TEST TWO-REF2"),
        "by_note": add_txn(db, acc, "credit", 3_000, "2026-10-04", narration="NEFT-TEST THREE-REF3"),
        "by_narration": add_txn(db, acc, "debit", 4_000, "2026-10-05", narration="ATM CASH WITHDRAWAL TESTTOWN"),
        "nothing": add_txn(db, acc, "debit", 5_000, "2026-10-06", narration="UPI-TEST FIVE-REF5"),
    }
    db.execute('UPDATE "transaction" SET party_id = ? WHERE id = ?', (shop, r["by_payee"]))
    db.execute("UPDATE \"transaction\" SET person_id = ?, person_source = 'manual' WHERE id = ?", (friend, r["by_person"]))
    db.execute('UPDATE "transaction" SET note = ? WHERE id = ?', ("Birthday gift for Anu", r["by_note"]))
    return r


def test_a_word_is_found_in_the_payee_the_person_the_note_and_the_narration(client: TestClient,
                                                                            db: sqlite3.Connection) -> None:
    r = seed(db)
    assert found(client, q="grocer") == {r["by_payee"]}
    assert found(client, q="person one") == {r["by_person"]}
    assert found(client, q="birthday") == {r["by_note"]}
    assert found(client, q="withdrawal") == {r["by_narration"]}


def test_case_does_not_matter(client: TestClient, db: sqlite3.Connection) -> None:
    r = seed(db)
    assert found(client, q="GREEN GROCER") == {r["by_payee"]}
    assert found(client, q="tESTtown") == {r["by_narration"]}


def test_every_word_must_match_but_not_in_the_same_field(client: TestClient, db: sqlite3.Connection) -> None:
    r = seed(db)
    assert found(client, q="grocer ref1") == {r["by_payee"]}
    assert found(client, q="grocer birthday") == set()


def test_percent_and_underscore_are_plain_characters(client: TestClient, db: sqlite3.Connection) -> None:
    seed(db)
    assert found(client, q="%") == set()
    assert found(client, q="_") == set()


def test_blank_text_keeps_every_row(client: TestClient, db: sqlite3.Connection) -> None:
    r = seed(db)
    assert found(client, q="   ") == set(r.values())


def test_text_works_with_the_other_filters(client: TestClient, db: sqlite3.Connection) -> None:
    r = seed(db)
    assert found(client, q="test", direction="credit") == {r["by_note"]}
    assert found(client, q="person", date_to="2026-10-03") == {r["by_person"]}
    assert found(client, q="person", date_to="2026-10-02") == set()


def test_a_very_long_text_is_refused(client: TestClient) -> None:
    assert client.get("/api/transactions", params={"q": "x" * 201}).status_code == 422
