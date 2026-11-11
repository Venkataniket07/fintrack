"""Rows set by hand in the similar-rows offer, changing them on purpose, and taking a bulk apply back.
All data is invented."""

import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import categorize
from tests.api.test_similar_api import SHOP, SHOP_AGAIN, SHOP_RENAMED, state
from tests.api.test_transactions_api import CATS, error, put
from tests.repo.conftest import add_account, add_party, add_txn

FRIEND = "UPI-TEST FRIEND ONE-FRIEND.ONE@OKTEST-TEST0000001-612345678901-DINNER"
FRIEND_AGAIN = "UPI-TEST FRIEND ONE-FRIEND.ONE@OKTEST-TEST0000001-612345678902-MOVIE"
FRIEND_THIRD = "UPI-TEST FRIEND ONE-FRIEND.ONE@OKTEST-TEST0000001-612345678903-CAB"


@pytest.fixture(autouse=True)
def cats(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "categories.yaml"
    path.write_text(CATS, encoding="utf-8")
    monkeypatch.setattr(categorize, "CATEGORIES_FILE", path)
    monkeypatch.setattr(categorize, "_active", None)
    return path


def listed(client: TestClient, txn_id: int, **params: str) -> list[int]:
    r = client.get(f"/api/transactions/{txn_id}/similar", params=params)
    assert r.status_code == 200, r.text
    assert r.json()["count"] == len(r.json()["items"])
    return [t["id"] for t in r.json()["items"]]


def apply(client: TestClient, txn_id: int, body: dict[str, Any]) -> Any:
    return client.post(f"/api/transactions/{txn_id}/similar/apply", json=body)


def people(db: sqlite3.Connection) -> dict[int, tuple[int | None, str | None]]:
    return {r[0]: (r[1], r[2]) for r in db.execute('SELECT id, person_id, person_source FROM "transaction"')}


def test_hand_set_rows_are_listed_only_when_asked_for(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src = put(db, acc, "2026-01-05", narration=SHOP)
    manual = put(db, acc, "2026-01-06", narration=SHOP_AGAIN, category="refund", source="manual")
    rule = put(db, acc, "2026-01-07", narration=SHOP_RENAMED, category="shopping", source="rule")
    assert listed(client, src) == [rule]
    assert listed(client, src, include_manual="true") == [rule, manual]


def test_hand_set_people_are_listed_when_asked_for(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src = add_txn(db, acc, narration=FRIEND, date="2026-01-05")
    by_hand = add_txn(db, acc, narration=FRIEND_AGAIN, date="2026-01-09")
    free = add_txn(db, acc, narration=FRIEND_THIRD, date="2026-01-11", balance=80000)
    r = client.patch(f"/api/transactions/{by_hand}", json={"person_id": add_party(db, "Test Friend Two", "person")})
    assert r.status_code == 200, r.text
    assert listed(client, src, **{"for": "person"}) == [free]
    assert listed(client, src, **{"for": "person", "include_manual": "true"}) == [free, by_hand]


def test_apply_changes_hand_set_rows_only_when_they_are_named_apart(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src = put(db, acc, "2026-01-05", narration=SHOP, category="shopping", source="manual")
    manual = put(db, acc, "2026-01-06", narration=SHOP_AGAIN, category="refund", source="manual")
    free = put(db, acc, "2026-01-07", narration=SHOP_RENAMED)

    refused = apply(client, src, {"category_key": "shopping", "transaction_ids": [free, manual]})
    assert (refused.status_code, error(refused)["code"]) == (409, "rows_changed")
    assert state(db)[manual] == ("refund", "manual")

    r = apply(client, src, {"category_key": "shopping", "transaction_ids": [free], "hand_set_ids": [manual]})
    assert r.status_code == 200, r.text
    assert r.json()["changed"] == 2
    assert state(db)[manual] == state(db)[free] == ("shopping", "manual")


def test_a_hand_set_row_alone_can_be_changed(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src = put(db, acc, "2026-01-05", narration=SHOP)
    manual = put(db, acc, "2026-01-06", narration=SHOP_AGAIN, category="refund", source="manual")
    r = apply(client, src, {"category_key": "food", "hand_set_ids": [manual]})
    assert (r.status_code, r.json()["changed"]) == (200, 1)
    assert state(db)[manual] == ("food", "manual")


def test_a_row_named_as_hand_set_that_is_not_refuses_everything(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src = put(db, acc, "2026-01-05", narration=SHOP)
    manual = put(db, acc, "2026-01-06", narration=SHOP_AGAIN, category="refund", source="manual")
    free = put(db, acc, "2026-01-07", narration=SHOP_RENAMED)
    stranger = put(db, acc, "2026-01-08", narration="IMPS-428157026989-TEST PAYEE ONE-HDFC-XXXXXXXXXX1234-NOTE",
                   category="refund", source="manual")
    before = state(db)
    for body in ({"transaction_ids": [manual], "hand_set_ids": [free]},  # not by hand, so not an override
                 {"hand_set_ids": [manual, stranger]},  # not similar
                 {"hand_set_ids": [src]}):  # the row itself
        r = apply(client, src, {"category_key": "food", **body})
        assert (r.status_code, error(r)["code"]) == (409, "rows_changed"), body
        assert state(db) == before


def test_apply_says_what_each_row_was_before(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src = put(db, acc, "2026-01-05", narration=SHOP)
    manual = put(db, acc, "2026-01-06", narration=SHOP_AGAIN, category="refund", source="manual")
    rule = put(db, acc, "2026-01-07", narration=SHOP_RENAMED, category="shopping", source="rule")
    none = put(db, acc, "2026-01-08", narration=SHOP_AGAIN.replace("428157026990", "428157026999"))
    r = apply(client, src, {"category_key": "food", "transaction_ids": [rule, none], "hand_set_ids": [manual]})
    assert sorted(r.json()["previous"], key=lambda p: p["id"]) == [
        {"id": manual, "value": "refund", "source": "manual"},
        {"id": rule, "value": "shopping", "source": "rule"},
        {"id": none, "value": None, "source": "none"}]


def test_undo_puts_every_row_back_as_it_was(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src = put(db, acc, "2026-01-05", narration=SHOP)
    manual = put(db, acc, "2026-01-06", narration=SHOP_AGAIN, category="refund", source="manual")
    rule = put(db, acc, "2026-01-07", narration=SHOP_RENAMED, category="shopping", source="rule")
    none = put(db, acc, "2026-01-08", narration=SHOP_AGAIN.replace("428157026990", "428157026999"))
    before = state(db)
    done = apply(client, src, {"category_key": "food", "transaction_ids": [rule, none], "hand_set_ids": [manual]}).json()

    r = client.post("/api/transactions/similar/undo", json={"category_key": "food", "rows": done["previous"]})
    assert (r.status_code, r.json()) == (200, {"restored": 3})
    assert state(db) == before


def test_undo_leaves_a_row_changed_since(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src = put(db, acc, "2026-01-05", narration=SHOP)
    a = put(db, acc, "2026-01-06", narration=SHOP_AGAIN)
    b = put(db, acc, "2026-01-07", narration=SHOP_RENAMED)
    done = apply(client, src, {"category_key": "food", "transaction_ids": [a, b]}).json()
    assert client.patch(f"/api/transactions/{b}", json={"category_key": "refund"}).status_code == 200

    r = client.post("/api/transactions/similar/undo", json={"category_key": "food", "rows": done["previous"]})
    assert r.json() == {"restored": 1}
    assert state(db)[a] == (None, "none")
    assert state(db)[b] == ("refund", "manual")  # the user's later choice stays


def test_undo_twice_changes_nothing_the_second_time(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src = put(db, acc, "2026-01-05", narration=SHOP)
    a = put(db, acc, "2026-01-06", narration=SHOP_AGAIN)
    done = apply(client, src, {"category_key": "food", "transaction_ids": [a]}).json()
    body = {"category_key": "food", "rows": done["previous"]}
    assert client.post("/api/transactions/similar/undo", json=body).json() == {"restored": 1}
    assert client.post("/api/transactions/similar/undo", json=body).json() == {"restored": 0}
    assert state(db)[a] == (None, "none")


def test_a_person_applied_to_hand_set_rows_can_be_taken_back(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src = add_txn(db, acc, narration=FRIEND, date="2026-01-05")
    mine = add_txn(db, acc, narration=FRIEND_AGAIN, date="2026-01-09")
    free = add_txn(db, acc, narration=FRIEND_THIRD, date="2026-01-11", balance=80000)
    wrong, right = add_party(db, "Test Friend Two", "person"), add_party(db, "Test Friend One", "person")
    assert client.patch(f"/api/transactions/{mine}", json={"person_id": wrong}).status_code == 200
    before = people(db)

    r = apply(client, src, {"person_id": right, "transaction_ids": [free], "hand_set_ids": [mine]})
    assert r.status_code == 200, r.text
    assert people(db)[mine] == people(db)[free] == (right, "manual")
    assert sorted(r.json()["previous"], key=lambda p: p["id"]) == [
        {"id": mine, "value": wrong, "source": "manual"}, {"id": free, "value": None, "source": None}]

    u = client.post("/api/transactions/similar/undo", json={"person_id": right, "rows": r.json()["previous"]})
    assert u.json() == {"restored": 2}
    assert people(db) == before


@pytest.mark.parametrize("rows", [
    [{"id": 1, "value": "food", "source": "none"}],  # a category with no row's source
    [{"id": 1, "value": None, "source": "rule"}],
    [{"id": 1, "value": "food", "source": "other"}],
    [],
])
def test_undo_refuses_rows_the_table_could_not_hold(client: TestClient, rows: list[dict[str, Any]]) -> None:
    r = client.post("/api/transactions/similar/undo", json={"category_key": "food", "rows": rows})
    assert r.status_code == 422


def test_undo_needs_a_session_and_one_of_category_or_person(anon: TestClient, client: TestClient) -> None:
    assert anon.post("/api/transactions/similar/undo", json={}).status_code == 401
    row = {"id": 1, "value": None, "source": "none"}
    assert client.post("/api/transactions/similar/undo", json={"rows": [row]}).status_code == 422
    assert client.post("/api/transactions/similar/undo",
                       json={"category_key": "food", "person_id": 1, "rows": [row]}).status_code == 422
