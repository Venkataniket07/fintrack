"""categories.yaml is only the default a database starts with: a mistake in it matters at the first run and nowhere else.
All data is invented."""

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import categorize
from app.main import app
from app.repo import rules as repo
from app.services import rules_seed
from tests.api.conftest import BASE
from tests.repo.conftest import add_account, add_txn

GOOD = """categories:
  - {key: food, label: Food, kind: expense, keywords: [swiggy]}
"""
BAD = GOOD + "  - {key: dining, label: Dining, kind: spend, keywords: [zomato]}\n"


@pytest.fixture
def rules(db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "categories.yaml"
    path.write_text(GOOD, encoding="utf-8")
    monkeypatch.setattr(categorize, "CATEGORIES_FILE", path)
    return path


def test_a_bad_default_file_is_refused_with_its_line_and_stores_nothing(rules: Path, db: sqlite3.Connection) -> None:
    rules.write_text(BAD, encoding="utf-8")
    with pytest.raises(rules_seed.RulesSeedError) as e:
        rules_seed.ensure_seeded(db)
    assert e.value.code == "bad_file" and "line 3" in str(e.value) and "unknown kind 'spend'" in str(e.value)
    assert repo.active_info(db) is None and repo.list_infos(db) == []


def test_the_app_does_not_start_on_a_new_database_with_a_bad_default_file(rules: Path, db: sqlite3.Connection) -> None:
    rules.write_text(BAD, encoding="utf-8")
    with pytest.raises(rules_seed.RulesSeedError):
        with TestClient(app, base_url=BASE):
            pass


def test_the_app_starts_on_a_new_database_and_stores_the_default(rules: Path, db: sqlite3.Connection) -> None:
    with TestClient(app, base_url=BASE) as c:  # runs the startup
        assert c.get("/api/health").json()["status"] == "ok"
    info = repo.active_info(db)
    assert info is not None and info.source == "seed" and [c.key for c in repo.load(db, info.id).categories] == ["food"]


def test_a_stored_ruleset_makes_the_file_irrelevant(rules: Path, db: sqlite3.Connection, client: TestClient) -> None:
    client.get("/api/categories")  # stores the default
    rules.write_text(BAD, encoding="utf-8")
    add_txn(db, add_account(db), narration="UPI-SWIGGY-SWIGGY@YBL-YESB0YBLUPI-428157026989-ORDER")
    with TestClient(app, base_url=BASE) as c:
        assert c.get("/api/health").json()["status"] == "ok"
    assert [c["key"] for c in client.get("/api/categories").json()] == ["food"]


def test_seeding_runs_once(rules: Path, db: sqlite3.Connection) -> None:
    rules_seed.ensure_seeded(db)
    rules_seed.ensure_seeded(db)
    assert len(repo.list_infos(db)) == 1
