"""The active ruleset is what the categories API, reports, transactions, recurring and the CSV read. All data is invented."""

import sqlite3
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.services import backup, recurring, reports
from tests.api.test_reports_api import lines, row, summary
from tests.repo.conftest import add_account, add_txn
from tests.repo.rules_support import A, NARRATIONS, cats, store

NO_FOOD = "\n".join(line for line in A.splitlines() if "key: food" not in line)
WITH_SIP = A + "  - {key: sip, label: Monthly SIP, kind: investment, keywords: [mutual]}\n"


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reports, "today", lambda: date(2026, 10, 26))


@pytest.fixture
def a_rules(db: sqlite3.Connection) -> None:
    store(db, A)


# the categories API


@pytest.mark.usefixtures("a_rules")
def test_the_categories_are_the_active_rulesets(client: TestClient, db: sqlite3.Connection) -> None:
    assert [c["key"] for c in client.get("/api/categories").json()] == [c.key for c in cats(A).items]
    assert client.get("/api/categories").json()[0] == {"key": "food", "label": "Food", "kind": "expense", "exclude_from_spend": False}
    store(db, WITH_SIP)
    assert "sip" in [c["key"] for c in client.get("/api/categories").json()]


# reports and rows read the stored rules


@pytest.mark.usefixtures("a_rules")
def test_a_category_the_active_ruleset_lacks_is_in_no_total(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    row(db, acc, "debit", 500, "2026-10-05", "food")
    row(db, acc, "debit", 700, "2026-10-06", "shopping")
    before = summary(client, date_from="2026-10-01", date_to="2026-10-26")
    assert lines(before["expense"]) == {"food": (1, 500), "shopping": (1, 700)}
    store(db, NO_FOOD)
    after = summary(client, date_from="2026-10-01", date_to="2026-10-26")
    assert lines(after["expense"]) == {"shopping": (1, 700)}
    assert [(ln["key"], ln["count"]) for ln in after["unknown_category"]] == [("food", 1)]


@pytest.mark.usefixtures("a_rules")
def test_a_category_added_to_the_rules_is_accepted_for_a_row(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    t = add_txn(db, acc, narration=NARRATIONS["other"].format(n=1))
    assert client.patch(f"/api/transactions/{t}", json={"category_key": "sip"}).json()["detail"]["code"] == "unknown_category"
    store(db, WITH_SIP)
    r = client.patch(f"/api/transactions/{t}", json={"category_key": "sip"})
    assert r.status_code == 200 and r.json()["category_source"] == "manual"


@pytest.mark.usefixtures("a_rules")
def test_the_kind_filter_uses_the_stored_categories(client: TestClient, db: sqlite3.Connection) -> None:
    store(db, WITH_SIP)
    acc = add_account(db)
    t = row(db, acc, "debit", 900, "2026-10-05", "sip")
    r = client.get("/api/transactions", params={"kind": "invest", "date_from": "2026-10-01", "date_to": "2026-10-26"})
    assert r.status_code == 200, r.text
    assert [i["id"] for i in r.json()["items"]] == [t]


@pytest.mark.usefixtures("a_rules")
def test_the_csv_names_categories_by_the_stored_labels(db: sqlite3.Connection, tmp_path: Path) -> None:
    acc = add_account(db)
    t = add_txn(db, acc, narration=NARRATIONS["swiggy"].format(n=1))
    db.execute('UPDATE "transaction" SET category_key = ?, category_source = ? WHERE id = ?', ("food", "rule", t))
    store(db, A.replace("key: food, label: Food,", "key: food, label: Eating out,"))
    out = tmp_path / "t.csv"
    backup.write_csv(db, out)
    assert ",Eating out,rule," in out.read_text(encoding="utf-8-sig")


@pytest.mark.usefixtures("a_rules")
def test_recurring_counts_the_stored_investment_categories(db: sqlite3.Connection) -> None:
    store(db, WITH_SIP)
    assert recurring._invests(db, {"sip": 3, None: 1})
    assert not recurring._invests(db, {"sip": 1, "food": 3})
