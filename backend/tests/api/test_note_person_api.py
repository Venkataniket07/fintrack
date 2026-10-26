"""A note and a person on a row, and the person applied to similar rows (task R.3). All data is invented."""

import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import categorize
from tests.repo.conftest import add_account, add_party, add_txn

CATS = """
refund_category: refund
categories:
  - {key: food, label: Food & Dining, kind: expense, keywords: [swiggy]}
  - {key: refund, label: Refund, kind: income, keywords: [refund]}
"""
FRIEND = "UPI-TEST FRIEND ONE-FRIEND.ONE@OKTEST-TEST0000001-612345678901-DINNER"
FRIEND_AGAIN = "UPI-TEST FRIEND ONE-FRIEND.ONE@OKTEST-TEST0000001-612345678902-MOVIE"
OTHER = "UPI-TEST FRIEND TWO-FRIEND.TWO@OKTEST-TEST0000001-612345678903-CAB"


@pytest.fixture(autouse=True)
def cats(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "categories.yaml"
    path.write_text(CATS, encoding="utf-8")
    monkeypatch.setattr(categorize, "CATEGORIES_FILE", path)
    monkeypatch.setattr(categorize, "_active", None)
    return path


def ok(r: Any, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def code(r: Any, status: int) -> str:
    assert r.status_code == status, r.text
    return r.json()["detail"]["code"]


def row(client: TestClient, tid: int) -> dict[str, Any]:
    items = ok(client.get("/api/transactions"))["items"]
    return next(t for t in items if t["id"] == tid)


def person(db: sqlite3.Connection, name: str = "Test Friend One") -> int:
    return add_party(db, name, "person")


# --- note ---

def test_a_row_has_no_note_at_first(client: TestClient, db: sqlite3.Connection) -> None:
    tid = add_txn(db, add_account(db), narration=FRIEND)
    t = row(client, tid)
    assert (t["note"], t["person_id"], t["person_name"]) == (None, None, None)


def test_a_note_is_saved_trimmed_and_returned(client: TestClient, db: sqlite3.Connection) -> None:
    tid = add_txn(db, add_account(db), narration=FRIEND)
    t = ok(client.patch(f"/api/transactions/{tid}", json={"note": "  Shared dinner, my half  "}))
    assert t["note"] == "Shared dinner, my half"
    assert row(client, tid)["note"] == "Shared dinner, my half"


def test_a_blank_note_or_null_clears_it(client: TestClient, db: sqlite3.Connection) -> None:
    tid = add_txn(db, add_account(db), narration=FRIEND)
    ok(client.patch(f"/api/transactions/{tid}", json={"note": "First"}))
    assert ok(client.patch(f"/api/transactions/{tid}", json={"note": "   "}))["note"] is None
    ok(client.patch(f"/api/transactions/{tid}", json={"note": "Again"}))
    assert ok(client.patch(f"/api/transactions/{tid}", json={"note": None}))["note"] is None


def test_a_note_of_500_characters_is_kept_and_501_refused(client: TestClient, db: sqlite3.Connection) -> None:
    tid = add_txn(db, add_account(db), narration=FRIEND)
    assert ok(client.patch(f"/api/transactions/{tid}", json={"note": "n" * 500}))["note"] == "n" * 500
    assert code(client.patch(f"/api/transactions/{tid}", json={"note": "n" * 501}), 400) == "note_too_long"
    assert row(client, tid)["note"] == "n" * 500


def test_a_note_alone_leaves_the_category_alone(client: TestClient, db: sqlite3.Connection) -> None:
    tid = add_txn(db, add_account(db), narration=FRIEND)
    db.execute("UPDATE \"transaction\" SET category_key = 'food', category_source = 'rule' WHERE id = ?", (tid,))
    t = ok(client.patch(f"/api/transactions/{tid}", json={"note": "Dinner"}))
    assert (t["category_key"], t["category_source"]) == ("food", "rule")


def test_an_empty_body_is_refused(client: TestClient, db: sqlite3.Connection) -> None:
    tid = add_txn(db, add_account(db), narration=FRIEND)
    assert client.patch(f"/api/transactions/{tid}", json={}).status_code == 422


def test_a_note_on_a_missing_row_is_404(client: TestClient) -> None:
    assert code(client.patch("/api/transactions/999", json={"note": "x"}), 404) == "transaction_not_found"


def test_a_category_reload_keeps_notes_and_persons(client: TestClient, db: sqlite3.Connection,
                                                   cats: Path) -> None:
    tid = add_txn(db, add_account(db), narration=FRIEND)
    pid = person(db)
    ok(client.patch(f"/api/transactions/{tid}", json={"note": "Dinner", "person_id": pid}))
    cats.write_text(CATS + "  - {key: friends, label: Friends, kind: expense, keywords: [friend]}\n", encoding="utf-8")
    ok(client.post("/api/categories/reload"))
    t = row(client, tid)
    assert (t["note"], t["person_id"]) == ("Dinner", pid)


# --- person ---

def test_a_person_is_set_and_named_on_the_row(client: TestClient, db: sqlite3.Connection) -> None:
    tid = add_txn(db, add_account(db), narration=FRIEND)
    pid = person(db)
    t = ok(client.patch(f"/api/transactions/{tid}", json={"person_id": pid}))
    assert (t["person_id"], t["person_name"], t["description"]) == (pid, "Test Friend One", "Test Friend One")
    stored = db.execute('SELECT party_id, party_source FROM "transaction" WHERE id = ?', (tid,)).fetchone()
    assert stored == (pid, "manual")


def test_a_person_and_a_category_can_be_set_together(client: TestClient, db: sqlite3.Connection) -> None:
    tid = add_txn(db, add_account(db), narration=FRIEND)
    pid = person(db)
    t = ok(client.patch(f"/api/transactions/{tid}", json={"person_id": pid, "category_key": "food"}))
    assert (t["person_id"], t["category_key"], t["category_source"]) == (pid, "food", "manual")


def test_null_clears_the_person_and_is_remembered_as_the_users_choice(client: TestClient,
                                                                       db: sqlite3.Connection) -> None:
    tid = add_txn(db, add_account(db), narration=FRIEND)
    ok(client.patch(f"/api/transactions/{tid}", json={"person_id": person(db)}))
    t = ok(client.patch(f"/api/transactions/{tid}", json={"person_id": None}))
    assert t["person_id"] is None
    stored = db.execute('SELECT party_id, party_source FROM "transaction" WHERE id = ?', (tid,)).fetchone()
    assert stored == (None, "manual")


@pytest.mark.parametrize("kind", ["merchant", "self"])
def test_only_a_person_can_be_set(client: TestClient, db: sqlite3.Connection, kind: str) -> None:
    tid = add_txn(db, add_account(db), narration=FRIEND)
    pid = db.execute("SELECT id FROM party WHERE kind = 'self'").fetchone()[0] if kind == "self" \
        else add_party(db, "Test Merchant One", kind)
    assert code(client.patch(f"/api/transactions/{tid}", json={"person_id": pid}), 400) == "unknown_person"
    assert code(client.patch(f"/api/transactions/{tid}", json={"person_id": 999}), 400) == "unknown_person"
    assert row(client, tid)["person_id"] is None


def test_a_refused_field_writes_nothing_else(client: TestClient, db: sqlite3.Connection) -> None:
    tid = add_txn(db, add_account(db), narration=FRIEND)
    r = client.patch(f"/api/transactions/{tid}", json={"note": "Kept?", "person_id": 999})
    assert code(r, 400) == "unknown_person"
    assert row(client, tid)["note"] is None


# --- description ---

def test_description_is_the_counterparty_name_without_a_person(client: TestClient, db: sqlite3.Connection) -> None:
    tid = add_txn(db, add_account(db), narration=FRIEND)
    assert row(client, tid)["description"] == "Test Friend One"


def test_description_falls_back_to_the_cleaned_narration(client: TestClient, db: sqlite3.Connection) -> None:
    tid = add_txn(db, add_account(db), narration="CHQ DEP 000123 TEST BRANCH")
    d = row(client, tid)["description"]
    assert d and "TEST BRANCH" in d.upper()


# --- similar rows for a person ---

def test_similar_for_a_person_lists_the_same_vpa(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    tid = add_txn(db, acc, narration=FRIEND, date="2026-01-05")
    again = add_txn(db, acc, narration=FRIEND_AGAIN, date="2026-01-09")
    add_txn(db, acc, narration=OTHER, date="2026-01-10")
    s = ok(client.get(f"/api/transactions/{tid}/similar", params={"for": "person"}))
    assert (s["basis"], s["count"], [t["id"] for t in s["items"]]) == ("vpa", 1, [again])


def test_similar_for_a_person_skips_rows_given_a_person_by_hand_but_not_categorised_ones(
        client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    tid = add_txn(db, acc, narration=FRIEND, date="2026-01-05")
    by_hand = add_txn(db, acc, narration=FRIEND_AGAIN, date="2026-01-09")
    categorised = add_txn(db, acc, narration=FRIEND_AGAIN, date="2026-01-11", balance=80000)
    ok(client.patch(f"/api/transactions/{by_hand}", json={"person_id": person(db, "Test Friend Two")}))
    ok(client.patch(f"/api/transactions/{categorised}", json={"category_key": "food"}))
    s = ok(client.get(f"/api/transactions/{tid}/similar", params={"for": "person"}))
    assert [t["id"] for t in s["items"]] == [categorised]
    # and the category list is the other way round
    c = ok(client.get(f"/api/transactions/{tid}/similar"))
    assert [t["id"] for t in c["items"]] == [by_hand]


def test_apply_a_person_to_the_confirmed_similar_rows(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    tid = add_txn(db, acc, narration=FRIEND, date="2026-01-05")
    a = add_txn(db, acc, narration=FRIEND_AGAIN, date="2026-01-09")
    b = add_txn(db, acc, narration=FRIEND_AGAIN, date="2026-01-11", balance=80000)
    pid = person(db)
    r = ok(client.post(f"/api/transactions/{tid}/similar/apply", json={"person_id": pid, "transaction_ids": [a]}))
    assert r == {"changed": 1}
    assert row(client, a)["person_id"] == pid
    assert row(client, b)["person_id"] is None
    assert row(client, a)["category_source"] == "none"  # a person changes no category


def test_apply_a_person_to_a_row_that_is_not_similar_changes_nothing(client: TestClient,
                                                                    db: sqlite3.Connection) -> None:
    acc = add_account(db)
    tid = add_txn(db, acc, narration=FRIEND, date="2026-01-05")
    a = add_txn(db, acc, narration=FRIEND_AGAIN, date="2026-01-09")
    other = add_txn(db, acc, narration=OTHER, date="2026-01-10")
    r = client.post(f"/api/transactions/{tid}/similar/apply", json={"person_id": person(db),
                                                                    "transaction_ids": [a, other]})
    assert code(r, 409) == "rows_changed"
    assert row(client, a)["person_id"] is None


def test_apply_needs_a_category_or_a_person_not_both(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    tid = add_txn(db, acc, narration=FRIEND, date="2026-01-05")
    a = add_txn(db, acc, narration=FRIEND_AGAIN, date="2026-01-09")
    url = f"/api/transactions/{tid}/similar/apply"
    assert client.post(url, json={"transaction_ids": [a]}).status_code == 422
    both = {"category_key": "food", "person_id": person(db), "transaction_ids": [a]}
    assert client.post(url, json=both).status_code == 422


def test_apply_an_unknown_person_is_refused(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    tid = add_txn(db, acc, narration=FRIEND, date="2026-01-05")
    a = add_txn(db, acc, narration=FRIEND_AGAIN, date="2026-01-09")
    r = client.post(f"/api/transactions/{tid}/similar/apply", json={"person_id": 999, "transaction_ids": [a]})
    assert code(r, 400) == "unknown_person"
