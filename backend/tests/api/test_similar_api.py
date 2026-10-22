"""GET /api/transactions/{id}/similar and POST .../similar/apply (task 7.2). All data is invented."""

import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import categorize
from tests.api.test_transactions_api import CATS, error, put
from tests.repo.conftest import add_account

SHOP = "UPI-TEST SHOP TWO-TESTSHOP@YBL-YESB0YBLUPI-428157026989-ORDER"
SHOP_AGAIN = "UPI-TEST SHOP TWO-TESTSHOP@YBL-YESB0YBLUPI-428157026990-LUNCH"
SHOP_RENAMED = "UPI-TESTSHOP PRIVATE-TESTSHOP@YBL-YESB0YBLUPI-428157026991-TEA"  # same VPA, another name
SHOP_OTHER_VPA = "UPI-TEST SHOP TWO-OTHERSHOP@OKAXIS-YESB0YBLUPI-428157026992-X"  # same name, another VPA
PAYEE = "IMPS-428157026989-TEST PAYEE ONE-HDFC-XXXXXXXXXX1234-NOTE"
PAYEE_AGAIN = "IMPS-428157026990-TEST PAYEE ONE-ICIC-XXXXXXXXXX9999-OTHER"
PAYEE_NEFT = "NEFT CR-HDFC0000001-TEST PAYEE ONE-TEST USER-N0001"


@pytest.fixture(autouse=True)
def cats(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "categories.yaml"
    path.write_text(CATS, encoding="utf-8")
    monkeypatch.setattr(categorize, "CATEGORIES_FILE", path)
    monkeypatch.setattr(categorize, "_active", None)
    return path


def similar(client: TestClient, txn_id: int) -> dict[str, Any]:
    r = client.get(f"/api/transactions/{txn_id}/similar")
    assert r.status_code == 200, r.text
    return r.json()


def similar_ids(client: TestClient, txn_id: int) -> set[int]:
    return {t["id"] for t in similar(client, txn_id)["items"]}


def state(db: sqlite3.Connection) -> dict[int, tuple[str | None, str]]:
    return {r[0]: (r[1], r[2]) for r in db.execute('SELECT id, category_key, category_source FROM "transaction"')}


# --- GET similar ---

def test_needs_a_session(anon: TestClient) -> None:
    assert anon.get("/api/transactions/1/similar").status_code == 401
    assert anon.post("/api/transactions/1/similar/apply", json={}).status_code == 401


def test_an_unknown_row_is_404(client: TestClient) -> None:
    r = client.get("/api/transactions/999/similar")
    assert r.status_code == 404
    assert error(r)["code"] == "transaction_not_found"


def test_same_vpa_in_any_account_and_the_count_is_the_rows_listed(client: TestClient, db: sqlite3.Connection) -> None:
    a, b = add_account(db, name="Test Savings"), add_account(db, name="Test Current")
    src = put(db, a, "2026-01-05", narration=SHOP)
    same = put(db, a, "2026-01-06", narration=SHOP_AGAIN)
    other_account = put(db, b, "2026-01-07", narration=SHOP_RENAMED)  # the VPA decides, not the name
    put(db, a, "2026-01-08", narration=SHOP_OTHER_VPA)
    put(db, a, "2026-01-09", narration="UPI-TEST MERCHANT ONE-MERCHANT@YBL-YESB0YBLUPI-428157026993-X")

    s = similar(client, src)
    assert (s["basis"], s["match"]) == ("vpa", "testshop@ybl")
    assert [t["id"] for t in s["items"]] == [other_account, same]  # newest first
    assert s["count"] == len(s["items"]) == 2


def test_the_row_itself_is_not_listed(client: TestClient, db: sqlite3.Connection) -> None:
    src = put(db, add_account(db), narration=SHOP)
    s = similar(client, src)
    assert (s["count"], s["items"]) == (0, [])
    assert s["basis"] == "vpa"


def test_manual_rows_are_never_listed(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src = put(db, acc, "2026-01-05", narration=SHOP)
    manual = put(db, acc, "2026-01-06", narration=SHOP_AGAIN, category="refund", source="manual")
    rule = put(db, acc, "2026-01-07", narration=SHOP_RENAMED, category="shopping", source="rule")
    none = put(db, acc, "2026-01-08", narration=SHOP_AGAIN.replace("428157026990", "428157026999"))
    assert similar_ids(client, src) == {rule, none}
    assert manual not in similar_ids(client, src)


def test_without_a_vpa_the_cleaned_name_decides(client: TestClient, db: sqlite3.Connection) -> None:
    a, b = add_account(db, name="Test Savings"), add_account(db, name="Test Current")
    src = put(db, a, "2026-01-05", narration=PAYEE)
    imps = put(db, b, "2026-01-06", narration=PAYEE_AGAIN)  # other bank and account number, same name
    neft = put(db, a, "2026-01-07", narration=PAYEE_NEFT)
    put(db, a, "2026-01-08", narration="IMPS-428157026994-TEST PAYEE TWO-HDFC-XXXXXXXXXX1234-NOTE")

    s = similar(client, src)
    assert (s["basis"], s["match"]) == ("name", "Test Payee One")
    assert {t["id"] for t in s["items"]} == {imps, neft}
    assert s["count"] == 2


def test_a_name_match_may_be_a_row_that_has_a_vpa(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src = put(db, acc, "2026-01-05", narration=PAYEE_NEFT)
    upi = put(db, acc, "2026-01-06", narration=SHOP.replace("TEST SHOP TWO", "TEST PAYEE ONE"))
    assert similar_ids(client, src) == {upi}


def test_a_row_with_a_vpa_is_not_matched_by_name(client: TestClient, db: sqlite3.Connection) -> None:
    """A VPA match wins: the row has one, so a row that only shares the name is not offered."""
    acc = add_account(db)
    src = put(db, acc, "2026-01-05", narration=SHOP)
    by_vpa = put(db, acc, "2026-01-06", narration=SHOP_RENAMED)
    by_name_only = put(db, acc, "2026-01-07", narration=SHOP_OTHER_VPA)
    no_vpa_same_name = put(db, acc, "2026-01-08", narration=PAYEE_NEFT.replace("TEST PAYEE ONE", "TEST SHOP TWO"))
    got = similar_ids(client, src)
    assert got == {by_vpa}
    assert not {by_name_only, no_vpa_same_name} & got


def test_a_row_that_names_nobody_has_no_similar_rows(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src = put(db, acc, "2026-01-05", narration="ATM WDL TEST BRANCH 000321")
    put(db, acc, "2026-01-06", narration="ATM WDL TEST BRANCH 000322")
    assert similar(client, src) == {"basis": None, "match": None, "count": 0, "items": []}


def test_underscore_and_percent_in_a_vpa_are_literal(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src = put(db, acc, "2026-01-05", narration="UPI-TEST ONE-TEST_ONE@YBL-YESB0YBLUPI-428157026989-A")
    put(db, acc, "2026-01-06", narration="UPI-TEST TWO-TESTXONE@YBL-YESB0YBLUPI-428157026990-A")  # "_" is not a wildcard
    assert similar(client, src)["count"] == 0


# --- POST similar/apply ---

def test_apply_sets_the_confirmed_rows_by_hand_and_nothing_else(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src = put(db, acc, "2026-01-05", narration=SHOP, category="shopping", source="manual")
    a = put(db, acc, "2026-01-06", narration=SHOP_AGAIN)
    b = put(db, acc, "2026-01-07", narration=SHOP_RENAMED, category="food", source="rule")
    left_out = put(db, acc, "2026-01-08", narration=SHOP_AGAIN.replace("428157026990", "428157026999"))
    unrelated = put(db, acc, "2026-01-09", narration=PAYEE)
    before = state(db)

    shown = similar(client, src)["count"]
    r = client.post(f"/api/transactions/{src}/similar/apply", json={"category_key": "shopping", "transaction_ids": [a, b]})
    assert r.status_code == 200, r.text
    assert r.json() == {"changed": 2}
    assert shown == 3  # the user dropped one of the three offered

    after = state(db)
    assert after[a] == after[b] == ("shopping", "manual")
    assert {i: after[i] for i in (src, left_out, unrelated)} == {i: before[i] for i in (src, left_out, unrelated)}


def test_changed_equals_the_count_shown_when_all_are_confirmed(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src = put(db, acc, "2026-01-05", narration=SHOP)
    for day, narr in enumerate([SHOP_AGAIN, SHOP_RENAMED, SHOP_AGAIN.replace("428157026990", "428157026999")], 6):
        put(db, acc, f"2026-01-0{day}", narration=narr)
    s = similar(client, src)
    r = client.post(f"/api/transactions/{src}/similar/apply",
                    json={"category_key": "food", "transaction_ids": [t["id"] for t in s["items"]]})
    assert r.json()["changed"] == s["count"] == 3
    assert similar(client, src)["count"] == 0  # all are manual now


def test_a_manual_row_in_the_request_refuses_everything(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src = put(db, acc, "2026-01-05", narration=SHOP)
    ok = put(db, acc, "2026-01-06", narration=SHOP_AGAIN)
    manual = put(db, acc, "2026-01-07", narration=SHOP_RENAMED, category="refund", source="manual")
    before = state(db)
    r = client.post(f"/api/transactions/{src}/similar/apply", json={"category_key": "food", "transaction_ids": [ok, manual]})
    assert r.status_code == 409
    assert error(r)["code"] == "rows_changed"
    assert state(db) == before


def test_a_row_that_is_not_similar_refuses_everything(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src = put(db, acc, "2026-01-05", narration=SHOP)
    ok = put(db, acc, "2026-01-06", narration=SHOP_AGAIN)
    stranger = put(db, acc, "2026-01-07", narration=PAYEE)
    before = state(db)
    r = client.post(f"/api/transactions/{src}/similar/apply", json={"category_key": "food", "transaction_ids": [ok, stranger]})
    assert r.status_code == 409
    assert state(db) == before


def test_the_source_row_cannot_be_applied_to_itself(client: TestClient, db: sqlite3.Connection) -> None:
    src = put(db, add_account(db), narration=SHOP)
    r = client.post(f"/api/transactions/{src}/similar/apply", json={"category_key": "food", "transaction_ids": [src]})
    assert r.status_code == 409
    assert state(db)[src] == (None, "none")


def test_repeated_ids_count_once(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src = put(db, acc, "2026-01-05", narration=SHOP)
    a = put(db, acc, "2026-01-06", narration=SHOP_AGAIN)
    r = client.post(f"/api/transactions/{src}/similar/apply", json={"category_key": "food", "transaction_ids": [a, a]})
    assert r.json() == {"changed": 1}


def test_apply_with_an_unknown_category_or_row(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src = put(db, acc, "2026-01-05", narration=SHOP)
    a = put(db, acc, "2026-01-06", narration=SHOP_AGAIN)
    before = state(db)
    r = client.post(f"/api/transactions/{src}/similar/apply", json={"category_key": "groceries", "transaction_ids": [a]})
    assert (r.status_code, error(r)["code"]) == (400, "unknown_category")
    r = client.post("/api/transactions/999/similar/apply", json={"category_key": "food", "transaction_ids": [a]})
    assert (r.status_code, error(r)["code"]) == (404, "transaction_not_found")
    assert state(db) == before


@pytest.mark.parametrize("body", [{"category_key": "food", "transaction_ids": []}, {"category_key": "food"},
                                  {"transaction_ids": [1]}, {"category_key": "food", "transaction_ids": [1], "x": 1}])
def test_apply_needs_a_category_and_at_least_one_row(client: TestClient, db: sqlite3.Connection, body: dict[str, Any]) -> None:
    src = put(db, add_account(db), narration=SHOP)
    assert client.post(f"/api/transactions/{src}/similar/apply", json=body).status_code == 422


def test_applied_rows_survive_a_category_reload(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src = put(db, acc, "2026-01-05", narration="UPI-SWIGGY-SWIGGY@YBL-YESB0YBLUPI-428157026989-ORDER")
    other = put(db, acc, "2026-01-06", narration="UPI-SWIGGY-SWIGGY@YBL-YESB0YBLUPI-428157026990-ORDER")
    client.post("/api/categories/reload")  # both are food by rule now
    assert state(db)[other] == ("food", "rule")

    r = client.post(f"/api/transactions/{src}/similar/apply", json={"category_key": "refund", "transaction_ids": [other]})
    assert r.json() == {"changed": 1}
    assert client.post("/api/categories/reload").json()["manual"] == 1
    assert state(db)[other] == ("refund", "manual")
