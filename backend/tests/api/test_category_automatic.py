"""POST /api/transactions/{id}/category/automatic: a category the user chose goes back to what the rules say. Invented data."""

import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import categorize
from app.services.categories import recategorize
from tests.repo.conftest import add_account, add_link, add_txn

CATS = """
categories:
  - {key: fund_transfers, label: Fund transfers, kind: expense, channels: [IMPS]}
  - {key: food, label: Food & Dining, kind: expense, keywords: [swiggy]}
  - {key: shopping, label: Shopping, kind: expense, keywords: [amazon]}
  - {key: self_transfer, label: Self transfer, kind: transfer, exclude_from_spend: true}
"""
SWIGGY = "UPI-SWIGGY-SWIGGY@YBL-YESB0YBLUPI-428157026989-ORDER"
IMPS = "IMPS-400000000001-TEST OWNER NAME-TESTBANK-XXXXXXXX0002-TRANSFER"
PLAIN = "UPI-TEST MERCHANT ONE"


@pytest.fixture(autouse=True)
def cats(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "categories.yaml"
    path.write_text(CATS, encoding="utf-8")
    monkeypatch.setattr(categorize, "CATEGORIES_FILE", path)
    monkeypatch.setattr(categorize, "_active", None)
    return path


def put(db: sqlite3.Connection, account: int, narration: str, key: str | None, source: str,
        direction: str = "debit") -> int:
    t = add_txn(db, account, direction, 10000, "2026-01-05", 90000, narration=narration)
    db.execute('UPDATE "transaction" SET category_key = ?, category_source = ? WHERE id = ?', (key, source, t))
    return t


def state(db: sqlite3.Connection, txn_id: int) -> tuple[str | None, str]:
    return db.execute('SELECT category_key, category_source FROM "transaction" WHERE id = ?', (txn_id,)).fetchone()


def automatic(client: TestClient, txn_id: int) -> Any:
    return client.post(f"/api/transactions/{txn_id}/category/automatic")


def test_a_hand_chosen_category_goes_back_to_what_the_rules_say(client: TestClient, db: sqlite3.Connection) -> None:
    t = put(db, add_account(db), SWIGGY, "shopping", "manual")
    r = automatic(client, t)
    assert r.status_code == 200, r.text
    assert (r.json()["category_key"], r.json()["category_source"]) == ("food", "rule")
    assert state(db, t) == ("food", "rule")


def test_a_row_no_rule_knows_goes_back_to_no_category(client: TestClient, db: sqlite3.Connection) -> None:
    t = put(db, add_account(db), PLAIN, "food", "manual")
    r = automatic(client, t)
    assert (r.json()["category_key"], r.json()["category_source"]) == (None, "none")
    assert state(db, t) == (None, "none")


def test_a_later_rules_run_treats_it_as_a_rule_row(db: sqlite3.Connection, client: TestClient) -> None:
    t = put(db, add_account(db), SWIGGY, "fund_transfers", "manual")
    automatic(client, t)
    swapped = categorize.parse_categories(CATS.replace("keywords: [swiggy]", "keywords: [zomato]")
                                          .replace("keywords: [amazon]", "keywords: [swiggy]"))
    recategorize(db, swapped)
    assert state(db, t) == ("shopping", "rule")  # a row left manual would still say fund_transfers


def test_a_row_that_was_not_chosen_by_hand_is_left_as_it_is(client: TestClient, db: sqlite3.Connection) -> None:
    t = put(db, add_account(db), SWIGGY, "food", "rule")
    r = automatic(client, t)
    assert r.status_code == 200 and (r.json()["category_key"], r.json()["category_source"]) == ("food", "rule")


def test_only_that_row_changes(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    t, other = put(db, acc, SWIGGY, "shopping", "manual"), put(db, acc, SWIGGY + "-2", "shopping", "manual")
    automatic(client, t)
    assert state(db, other) == ("shopping", "manual")


def test_a_row_in_a_confirmed_transfer_goes_back_to_self_transfer(client: TestClient, db: sqlite3.Connection) -> None:
    a, b = add_account(db), add_account(db, "current", "Test Current", "indian_bank")
    d = put(db, a, IMPS, "shopping", "manual")
    c = put(db, b, IMPS, None, "none", direction="credit")
    add_link(db, a, b, 10000, d, c, "confirmed")
    assert (automatic(client, d).json()["category_key"], state(db, d)[1]) == ("self_transfer", "rule")


def test_an_unknown_row_is_404(client: TestClient) -> None:
    r = automatic(client, 999)
    assert r.status_code == 404 and r.json()["detail"]["code"] == "transaction_not_found"


def test_it_needs_a_session(anon: TestClient) -> None:
    assert anon.post("/api/transactions/1/category/automatic").status_code == 401
