"""A mistake in categories.yaml does not stop the app: it starts, runs without that file's rules and says so.
All data is invented."""

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import categorize
from app.main import app
from tests.api.conftest import BASE, PASSWORD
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
    monkeypatch.setattr(categorize, "_active", None)
    monkeypatch.setattr(categorize, "_problem", None)
    return path


def restart() -> None:
    """What a fresh process starts with."""
    categorize._active = None
    categorize._problem = None


def test_a_bad_file_at_startup_gives_no_rules_and_a_problem(rules: Path) -> None:
    rules.write_text(BAD, encoding="utf-8")
    assert categorize.active_categories().items == ()
    problem = categorize.categories_problem()
    assert problem is not None and (problem.source, problem.line) == ("categories.yaml", 3)
    assert "unknown kind 'spend'" in problem.detail


def test_a_good_file_has_no_problem(rules: Path) -> None:
    assert [c.key for c in categorize.active_categories().items] == ["food"]
    assert categorize.categories_problem() is None


def test_the_problem_is_logged(rules: Path, caplog: pytest.LogCaptureFixture) -> None:
    rules.write_text(BAD, encoding="utf-8")
    with caplog.at_level("WARNING"):
        categorize.active_categories()
    assert "categories.yaml has a problem on line 3" in caplog.text


def test_the_app_starts_with_a_bad_file(rules: Path) -> None:
    rules.write_text(BAD, encoding="utf-8")
    with TestClient(app, base_url=BASE) as c:  # runs the startup
        assert c.get("/api/health").json()["status"] == "ok"


def test_an_import_commits_uncategorised_and_manual_categories_stay(
        rules: Path, db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = add_account(db)
    kept = add_txn(db, acc, narration="UPI-SWIGGY-SWIGGY@YBL-YESB0YBLUPI-428157026989-ORDER")
    db.execute("UPDATE \"transaction\" SET category_key = 'food', category_source = 'manual' WHERE id = ?", (kept,))
    rules.write_text(BAD, encoding="utf-8")
    restart()
    with TestClient(app, base_url=BASE) as c:
        assert c.post("/api/auth/setup", json={"password": PASSWORD}).status_code == 200
        token = c.post("/api/imports/preview", files={"file": ("hdfc_statement.xlsx", fx["hdfc_statement.xlsx"])}).json()["token"]
        r = c.post("/api/imports/commit", json={"token": token, "account_id": acc})
        assert r.status_code == 200, r.text
    rows = db.execute('SELECT category_key, category_source FROM "transaction" WHERE id <> ?', (kept,)).fetchall()
    assert rows and set(rows) == {(None, "none")}
    assert db.execute('SELECT category_key, category_source FROM "transaction" WHERE id = ?', (kept,)).fetchone() == ("food", "manual")


def test_reload_with_a_bad_file_keeps_today_behaviour(rules: Path, client: TestClient) -> None:
    assert [c["key"] for c in client.get("/api/categories").json()] == ["food"]
    rules.write_text(BAD, encoding="utf-8")
    r = client.post("/api/categories/reload")
    assert r.status_code == 400 and "The previous categories are still in use." in r.json()["detail"]["message"]
    assert [c["key"] for c in client.get("/api/categories").json()] == ["food"]
    assert categorize.categories_problem() is None  # these are still the good rules


def test_fixing_the_file_and_reloading_brings_the_rules_back(rules: Path, client: TestClient) -> None:
    rules.write_text(BAD, encoding="utf-8")
    restart()
    assert client.get("/api/categories").json() == []
    assert categorize.categories_problem() is not None
    rules.write_text(GOOD, encoding="utf-8")
    assert client.post("/api/categories/reload").status_code == 200
    assert categorize.categories_problem() is None
    assert [c["key"] for c in client.get("/api/categories").json()] == ["food"]


def test_the_api_returns_the_problem_with_its_line_and_reason(rules: Path, client: TestClient) -> None:
    assert client.get("/api/categories/problem").json() == {"problem": None}
    rules.write_text(BAD, encoding="utf-8")
    restart()
    got = client.get("/api/categories/problem").json()["problem"]
    assert got["file"] == "categories.yaml" and got["line"] == 3 and "unknown kind 'spend'" in got["detail"]
    assert got["text"].startswith("categories.yaml has a problem on line 3: ")


def test_the_problem_goes_once_the_file_is_fixed_and_reloaded(rules: Path, client: TestClient) -> None:
    rules.write_text(BAD, encoding="utf-8")
    restart()
    assert client.get("/api/categories/problem").json()["problem"] is not None
    rules.write_text(GOOD, encoding="utf-8")
    client.post("/api/categories/reload")
    assert client.get("/api/categories/problem").json() == {"problem": None}


def test_the_problem_route_needs_a_session(rules: Path, anon: TestClient) -> None:
    assert anon.get("/api/categories/problem").status_code == 401
