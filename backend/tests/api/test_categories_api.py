"""GET /api/categories and POST /api/categories/reload (task 2.4). All data is invented."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import categorize, config
from app.main import app
from app.repo.db import connect
from tests.repo.conftest import add_account, add_txn

CATS = """
refund_category: refund
categories:
  - {key: food, label: Food & Dining, kind: expense, keywords: [swiggy]}
  - {key: refund, label: Refund, kind: income, keywords: [refund]}
  - {key: cash_withdrawal, label: Cash withdrawal, kind: transfer, channels: [ATM], exclude_from_spend: true}
"""


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Path, sqlite3.Connection]]:
    """A tmp database and a tmp categories.yaml; the categories in force are reset per test."""
    db_path, cat_file = tmp_path / "api.db", tmp_path / "categories.yaml"
    cat_file.write_text(CATS, encoding="utf-8")
    monkeypatch.setattr(config, "DB_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setattr(categorize, "CATEGORIES_FILE", cat_file)
    monkeypatch.setattr(categorize, "_active", None)
    conn = connect()
    yield cat_file, conn
    conn.close()


@pytest.mark.usefixtures("env")
def test_list_categories() -> None:
    r = TestClient(app).get("/api/categories")
    assert r.status_code == 200
    assert r.json() == [
        {"key": "food", "label": "Food & Dining", "kind": "expense", "keywords": ["swiggy"], "channels": [],
         "exclude_from_spend": False},
        {"key": "refund", "label": "Refund", "kind": "income", "keywords": ["refund"], "channels": [],
         "exclude_from_spend": False},
        {"key": "cash_withdrawal", "label": "Cash withdrawal", "kind": "transfer", "keywords": [],
         "channels": ["ATM"], "exclude_from_spend": True},
    ]


def test_reload_recategorizes_non_manual_rows(env: tuple[Path, sqlite3.Connection]) -> None:
    cat_file, conn = env
    acc = add_account(conn)
    swiggy = add_txn(conn, acc, narration="UPI-SWIGGY-SWIGGY@YBL-YESB0YBLUPI-428157026989-ORDER")
    atm = add_txn(conn, acc, narration="ATM WDL TEST BRANCH 000321", date="2026-01-06")
    manual = add_txn(conn, acc, narration="UPI-SWIGGY-SWIGGY@YBL-YESB0YBLUPI-428157026990-ORDER", date="2026-01-07")
    conn.execute("UPDATE \"transaction\" SET category_key = 'refund', category_source = 'manual' WHERE id = ?", (manual,))
    client = TestClient(app)

    r = client.post("/api/categories/reload")
    assert r.status_code == 200
    assert r.json() == {"categories": 3, "rows": 3, "changed": 3, "manual": 1}  # the manual row gets its channel

    cat_file.write_text(CATS.replace("[swiggy]", "[zomato]"), encoding="utf-8")
    assert client.post("/api/categories/reload").json() == {"categories": 3, "rows": 3, "changed": 1, "manual": 1}
    got = dict(conn.execute('SELECT id, category_key FROM "transaction"').fetchall())
    assert got == {swiggy: None, atm: "cash_withdrawal", manual: "refund"}
    assert client.get("/api/categories").json()[0]["keywords"] == ["zomato"]


def test_bad_file_is_reported_and_the_old_categories_stay(env: tuple[Path, sqlite3.Connection]) -> None:
    cat_file, conn = env
    acc = add_account(conn)
    add_txn(conn, acc, narration="UPI-SWIGGY-SWIGGY@YBL-YESB0YBLUPI-428157026989-ORDER")
    client = TestClient(app)
    client.post("/api/categories/reload")

    cat_file.write_text(CATS.replace("kind: expense", "kind: spend"), encoding="utf-8")
    r = client.post("/api/categories/reload")
    assert r.status_code == 400
    assert "unknown kind 'spend'" in r.json()["detail"]
    assert client.get("/api/categories").json()[0]["kind"] == "expense"
    assert conn.execute('SELECT category_key FROM "transaction"').fetchone()[0] == "food"
