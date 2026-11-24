"""GET /api/categories: the categories of the active ruleset. All data is invented."""

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import categorize
from tests.repo.rules_support import store

CATS = """
refund_category: refund
categories:
  - {key: food, label: Food & Dining, kind: expense, keywords: [swiggy]}
  - {key: refund, label: Refund, kind: income, keywords: [refund]}
  - {key: cash_withdrawal, label: Cash withdrawal, kind: transfer, channels: [ATM], exclude_from_spend: true}
"""


@pytest.fixture
def env(db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> sqlite3.Connection:
    """The tmp database (tests/api/conftest.py), whose first rules are the default from a tmp categories.yaml."""
    cat_file = tmp_path / "categories.yaml"
    cat_file.write_text(CATS, encoding="utf-8")
    monkeypatch.setattr(categorize, "CATEGORIES_FILE", cat_file)
    return db


def test_list_categories_is_the_default_rules_on_a_new_database(env: sqlite3.Connection, client: TestClient) -> None:
    r = client.get("/api/categories")
    assert r.status_code == 200
    assert r.json() == [
        {"key": "food", "label": "Food & Dining", "kind": "expense", "exclude_from_spend": False},
        {"key": "refund", "label": "Refund", "kind": "income", "exclude_from_spend": False},
        {"key": "cash_withdrawal", "label": "Cash withdrawal", "kind": "transfer", "exclude_from_spend": True},
    ]


def test_list_categories_follows_the_active_ruleset(env: sqlite3.Connection, client: TestClient) -> None:
    client.get("/api/categories")  # the default is stored
    store(env, CATS.replace("Food & Dining", "Eating out"))
    assert client.get("/api/categories").json()[0]["label"] == "Eating out"


def test_the_reload_and_problem_routes_are_gone(env: sqlite3.Connection, client: TestClient) -> None:
    assert client.post("/api/categories/reload").status_code in (404, 405)
    assert client.get("/api/categories/problem").status_code == 404


def test_the_list_needs_a_session(anon: TestClient) -> None:
    assert anon.get("/api/categories").status_code == 401
