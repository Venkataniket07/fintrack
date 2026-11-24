"""The engine in `db` mode: what the categories API, reports, transactions, recurring and the CSV read. All data is invented."""

import sqlite3
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import categorize, config
from app.services import backup, recurring, reports, rules_mode, rules_seed
from tests.api.test_reports_api import lines, row, summary
from tests.repo.conftest import add_account, add_txn
from tests.repo.rules_support import A, NARRATIONS, cats

NO_FOOD = "\n".join(line for line in A.splitlines() if "key: food" not in line)
WITH_SIP = A + "  - {key: sip, label: Monthly SIP, kind: investment, keywords: [mutual]}\n"


@pytest.fixture(autouse=True)
def file_is_a_and_engine_is_not_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "RULES_ENGINE", None)
    monkeypatch.setattr(categorize, "_active", cats(A))
    monkeypatch.setattr(categorize, "_problem", None)
    monkeypatch.setattr(reports, "today", lambda: date(2026, 10, 26))


def store(db: sqlite3.Connection, tmp_path: Path, text: str, name: str = "c.yaml") -> None:
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    rules_seed.import_categories(db, p, activate=True)


@pytest.fixture
def in_db_mode(db: sqlite3.Connection, tmp_path: Path) -> None:
    store(db, tmp_path, A)
    rules_mode.set_mode(db, "db")


# the categories API


@pytest.mark.usefixtures("in_db_mode")
def test_the_categories_are_the_active_rulesets(client: TestClient, db: sqlite3.Connection, tmp_path: Path) -> None:
    assert [c["key"] for c in client.get("/api/categories").json()] == [c.key for c in cats(A).items]
    assert client.get("/api/categories").json()[0] == {"key": "food", "label": "Food", "kind": "expense", "exclude_from_spend": False}
    store(db, tmp_path, WITH_SIP, "sip.yaml")
    assert "sip" in [c["key"] for c in client.get("/api/categories").json()]


@pytest.mark.usefixtures("in_db_mode")
def test_reloading_the_file_is_not_how_rules_change_any_more(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    t = add_txn(db, acc, narration=NARRATIONS["swiggy"].format(n=1))
    r = client.post("/api/categories/reload")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "use_rules_page"
    assert "Rules page" in r.json()["detail"]["message"]
    assert db.execute('SELECT category_key FROM "transaction" WHERE id = ?', (t,)).fetchone()[0] is None


@pytest.mark.usefixtures("in_db_mode")
def test_a_bad_categories_file_is_not_a_problem(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(categorize, "_active", categorize.Categories(()))
    monkeypatch.setattr(categorize, "_problem", categorize.FileProblem("categories.yaml", "bad", 3))
    assert client.get("/api/categories/problem").json() == {"problem": None}
    assert [c["key"] for c in client.get("/api/categories").json()] == [c.key for c in cats(A).items]


def test_in_legacy_mode_reload_still_works_and_the_list_is_the_files(client: TestClient, db: sqlite3.Connection,
                                                                    tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    f = tmp_path / "categories.yaml"
    f.write_text(A, encoding="utf-8")
    monkeypatch.setattr(categorize, "CATEGORIES_FILE", f)
    monkeypatch.setattr(categorize, "_active", None)
    assert client.post("/api/categories/reload").status_code == 200
    assert [c["key"] for c in client.get("/api/categories").json()] == [c.key for c in cats(A).items]


# reports and rows read the stored rules


@pytest.mark.usefixtures("in_db_mode")
def test_a_category_the_active_ruleset_lacks_is_in_no_total(client: TestClient, db: sqlite3.Connection, tmp_path: Path) -> None:
    acc = add_account(db)
    row(db, acc, "debit", 500, "2026-10-05", "food")
    row(db, acc, "debit", 700, "2026-10-06", "shopping")
    before = summary(client, date_from="2026-10-01", date_to="2026-10-26")
    assert lines(before["expense"]) == {"food": (1, 500), "shopping": (1, 700)}
    store(db, tmp_path, NO_FOOD, "nofood.yaml")
    after = summary(client, date_from="2026-10-01", date_to="2026-10-26")
    assert lines(after["expense"]) == {"shopping": (1, 700)}
    assert [(ln["key"], ln["count"]) for ln in after["unknown_category"]] == [("food", 1)]


@pytest.mark.usefixtures("in_db_mode")
def test_a_category_added_to_the_rules_is_accepted_for_a_row(client: TestClient, db: sqlite3.Connection, tmp_path: Path) -> None:
    acc = add_account(db)
    t = add_txn(db, acc, narration=NARRATIONS["other"].format(n=1))
    assert client.patch(f"/api/transactions/{t}", json={"category_key": "sip"}).json()["detail"]["code"] == "unknown_category"
    store(db, tmp_path, WITH_SIP, "sip.yaml")
    r = client.patch(f"/api/transactions/{t}", json={"category_key": "sip"})
    assert r.status_code == 200 and r.json()["category_source"] == "manual"


@pytest.mark.usefixtures("in_db_mode")
def test_the_kind_filter_uses_the_stored_categories(client: TestClient, db: sqlite3.Connection, tmp_path: Path) -> None:
    store(db, tmp_path, WITH_SIP, "sip.yaml")
    acc = add_account(db)
    t = row(db, acc, "debit", 900, "2026-10-05", "sip")
    r = client.get("/api/transactions", params={"kind": "invest", "date_from": "2026-10-01", "date_to": "2026-10-26"})
    assert r.status_code == 200, r.text
    assert [i["id"] for i in r.json()["items"]] == [t]


@pytest.mark.usefixtures("in_db_mode")
def test_the_csv_names_categories_by_the_stored_labels(db: sqlite3.Connection, tmp_path: Path) -> None:
    acc = add_account(db)
    t = add_txn(db, acc, narration=NARRATIONS["swiggy"].format(n=1))
    db.execute('UPDATE "transaction" SET category_key = ?, category_source = ? WHERE id = ?', ("food", "rule", t))
    store(db, tmp_path, A.replace("key: food, label: Food,", "key: food, label: Eating out,"), "renamed.yaml")
    out = tmp_path / "t.csv"
    backup.write_csv(db, out)
    assert ",Eating out,rule," in out.read_text(encoding="utf-8-sig")


@pytest.mark.usefixtures("in_db_mode")
def test_recurring_counts_the_stored_investment_categories(db: sqlite3.Connection, tmp_path: Path) -> None:
    store(db, tmp_path, WITH_SIP, "sip.yaml")
    assert recurring._invests(db, {"sip": 3, None: 1})
    assert not recurring._invests(db, {"sip": 1, "food": 3})
