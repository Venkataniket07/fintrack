"""The report totals for one invented ledger, pinned. A change to how rows get their category (a new rules engine) must
leave these figures as they are, and every row must sit in exactly one place."""

import sqlite3
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import config
from app.services import reports, rules_mode, rules_seed
from tests.api.test_reports_api import row, summary
from tests.repo.conftest import add_account

TODAY = date(2026, 10, 26)
FIRST, LAST = "2026-08-01", "2026-10-26"


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reports, "today", lambda: TODAY)


@pytest.fixture(autouse=True, params=["legacy", "db"])
def engine(request: pytest.FixtureRequest, db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> str:
    """The figures are the same whether the categories in force come from categories.yaml or from its stored copy."""
    monkeypatch.setattr(config, "RULES_ENGINE", None)
    if request.param == "db":
        rules_seed.import_categories(db)
        rules_mode.set_mode(db, "db")
    return request.param


@pytest.fixture
def ledger(db: sqlite3.Connection) -> int:
    acc = add_account(db)
    rows = [
        ("debit", 120000, "2026-08-03", "groceries"), ("debit", 45050, "2026-08-19", "groceries"),
        ("debit", 99900, "2026-09-02", "food_dining"), ("debit", 1, "2026-09-02", None),
        ("credit", 5000000, "2026-08-31", "salary"), ("credit", 5000000, "2026-09-30", "salary"),
        ("credit", 2500, "2026-09-10", "refund"), ("credit", 777, "2026-10-01", None),
        ("debit", 1000000, "2026-09-12", "investments"), ("credit", 250000, "2026-10-05", "investments"),
        ("debit", 200000, "2026-09-15", "cash_withdrawal"),
        ("debit", 31337, "2026-10-08", "no_such_category"), ("credit", 4242, "2026-10-09", "no_such_category"),
    ]
    for direction, amount, d, category in rows:
        row(db, acc, direction, amount, d, category)
    return len(rows)


def test_the_totals_do_not_move(client: TestClient, ledger: int) -> None:
    body = summary(client, date_from=FIRST, date_to=LAST)
    assert (body["expense"]["total_paise"], body["expense"]["count"]) == (120000 + 45050 + 99900 + 1, 4)
    assert (body["income"]["total_paise"], body["income"]["count"]) == (5000000 * 2 + 2500 + 777, 4)
    assert (body["investment"]["invested"]["total_paise"], body["investment"]["redeemed"]["total_paise"]) == (
        1000000, 250000)
    assert (body["excluded"]["count"], body["excluded"]["debit_paise"]) == (1, 200000)
    assert [(ln["key"], ln["count"]) for ln in body["unknown_category"]] == [("no_such_category", 2)]


def test_every_row_is_in_exactly_one_place(client: TestClient, ledger: int) -> None:
    body = summary(client, date_from=FIRST, date_to=LAST)
    placed = (body["expense"]["count"] + body["income"]["count"] + body["investment"]["invested"]["count"]
              + body["investment"]["redeemed"]["count"] + body["excluded"]["count"]
              + sum(ln["count"] for ln in body["unknown_category"]))
    assert placed == ledger


def test_the_months_add_up_to_the_summary(client: TestClient, ledger: int) -> None:
    body = summary(client, date_from=FIRST, date_to=LAST)
    r = client.get("/api/reports/monthly", params={"date_from": FIRST, "date_to": LAST})
    months: list[dict[str, Any]] = r.json()["months"]
    assert sum(m["spend_paise"] for m in months) == body["expense"]["total_paise"]
    assert sum(m["income_paise"] for m in months) == body["income"]["total_paise"]
    assert sum(m["invested_paise"] for m in months) == body["investment"]["invested"]["total_paise"]
