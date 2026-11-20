"""GET /api/categories and POST /api/categories/reload. All data is invented."""

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import categorize
from tests.repo.conftest import add_account, add_txn

CATS = """
refund_category: refund
categories:
  - {key: food, label: Food & Dining, kind: expense, keywords: [swiggy]}
  - {key: refund, label: Refund, kind: income, keywords: [refund]}
  - {key: cash_withdrawal, label: Cash withdrawal, kind: transfer, channels: [ATM], exclude_from_spend: true}
"""


@pytest.fixture
def env(db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, sqlite3.Connection]:
    """The tmp database (tests/api/conftest.py) and a tmp categories.yaml; the categories in force are
    reset per test."""
    cat_file = tmp_path / "categories.yaml"
    cat_file.write_text(CATS, encoding="utf-8")
    monkeypatch.setattr(categorize, "CATEGORIES_FILE", cat_file)
    monkeypatch.setattr(categorize, "_active", None)
    return cat_file, db


@pytest.mark.usefixtures("env")
def test_list_categories(client: TestClient) -> None:
    r = client.get("/api/categories")
    assert r.status_code == 200
    assert r.json() == [
        {"key": "food", "label": "Food & Dining", "kind": "expense", "keywords": ["swiggy"], "channels": [],
         "exclude_from_spend": False},
        {"key": "refund", "label": "Refund", "kind": "income", "keywords": ["refund"], "channels": [],
         "exclude_from_spend": False},
        {"key": "cash_withdrawal", "label": "Cash withdrawal", "kind": "transfer", "keywords": [],
         "channels": ["ATM"], "exclude_from_spend": True},
    ]


def test_reload_recategorizes_non_manual_rows(env: tuple[Path, sqlite3.Connection], client: TestClient) -> None:
    cat_file, conn = env
    acc = add_account(conn)
    swiggy = add_txn(conn, acc, narration="UPI-SWIGGY-SWIGGY@YBL-YESB0YBLUPI-428157026989-ORDER")
    atm = add_txn(conn, acc, narration="ATM WDL TEST BRANCH 000321", date="2026-01-06")
    manual = add_txn(conn, acc, narration="UPI-SWIGGY-SWIGGY@YBL-YESB0YBLUPI-428157026990-ORDER", date="2026-01-07")
    conn.execute("UPDATE \"transaction\" SET category_key = 'refund', category_source = 'manual' WHERE id = ?", (manual,))

    r = client.post("/api/categories/reload")
    assert r.status_code == 200
    assert r.json() == {"categories": 3, "rows": 3, "changed": 3, "manual": 1, "unknown_key": 0}  # the manual row gets its channel

    cat_file.write_text(CATS.replace("[swiggy]", "[zomato]"), encoding="utf-8")
    assert client.post("/api/categories/reload").json() == {"categories": 3, "rows": 3, "changed": 1, "manual": 1, "unknown_key": 0}
    got = dict(conn.execute('SELECT id, category_key FROM "transaction"').fetchall())
    assert got == {swiggy: None, atm: "cash_withdrawal", manual: "refund"}
    assert client.get("/api/categories").json()[0]["keywords"] == ["zomato"]


def test_bad_file_is_reported_and_the_old_categories_stay(env: tuple[Path, sqlite3.Connection],
                                                          client: TestClient) -> None:
    cat_file, conn = env
    acc = add_account(conn)
    add_txn(conn, acc, narration="UPI-SWIGGY-SWIGGY@YBL-YESB0YBLUPI-428157026989-ORDER")
    client.post("/api/categories/reload")

    cat_file.write_text(CATS.replace("kind: expense", "kind: spend"), encoding="utf-8")
    r = client.post("/api/categories/reload")
    assert r.status_code == 400
    assert "unknown kind 'spend'" in r.json()["detail"]["message"]
    assert client.get("/api/categories").json()[0]["kind"] == "expense"
    assert conn.execute('SELECT category_key FROM "transaction"').fetchone()[0] == "food"


def test_reload_counts_the_hand_set_rows_whose_key_is_no_longer_in_the_file(env: tuple[Path, sqlite3.Connection],
                                                                           client: TestClient) -> None:
    _, conn = env
    acc = add_account(conn)
    kept = add_txn(conn, acc, narration="UPI-ONE-ONE@YBL-YESB0YBLUPI-428157026989-X", date="2026-01-05")
    gone = add_txn(conn, acc, narration="UPI-TWO-TWO@YBL-YESB0YBLUPI-428157026990-X", date="2026-01-06")
    for t, key in ((kept, "food"), (gone, "old_key")):
        conn.execute("UPDATE \"transaction\" SET category_key = ?, category_source = 'manual' WHERE id = ?", (key, t))
    assert client.post("/api/categories/reload").json()["unknown_key"] == 1
    assert conn.execute('SELECT category_key FROM "transaction" WHERE id = ?', (gone,)).fetchone()[0] == "old_key"
