"""GET /api/reports/monthly: spends, income and invested for each month of a range. Invented data."""

import sqlite3
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.services import reports
from tests.api.test_reports_api import row, summary
from tests.repo.conftest import add_account, add_link

TODAY = date(2026, 10, 26)


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reports, "today", lambda: TODAY)


def monthly(client: TestClient, date_from: str, date_to: str) -> list[dict[str, Any]]:
    r = client.get("/api/reports/monthly", params={"date_from": date_from, "date_to": date_to})
    assert r.status_code == 200, r.text
    return r.json()["months"]


def test_every_route_needs_a_session(anon: TestClient) -> None:
    got = anon.get("/api/reports/monthly", params={"date_from": "2026-01-01", "date_to": "2026-01-31"})
    assert got.status_code == 401


def test_each_month_of_the_range_is_listed_with_its_spends_income_and_invested(
        client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    row(db, acc, "debit", 1000, "2026-08-10", "groceries")
    row(db, acc, "debit", 2000, "2026-09-03", "groceries")
    row(db, acc, "credit", 50000, "2026-09-30", "salary")
    row(db, acc, "debit", 7000, "2026-09-12", "investments")
    months = monthly(client, "2026-08-01", "2026-10-26")
    assert [m["month"] for m in months] == ["2026-08", "2026-09", "2026-10"]
    assert [(m["spend_paise"], m["income_paise"], m["invested_paise"]) for m in months] == [
        (1000, 0, 0), (2000, 50000, 7000), (0, 0, 0)]
    assert (months[1]["spend_count"], months[1]["income_count"], months[1]["invested_count"]) == (1, 1, 1)


def test_a_month_the_range_cuts_short_says_which_days_it_holds(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    row(db, acc, "debit", 100, "2026-08-05", "groceries")  # before the range
    row(db, acc, "debit", 200, "2026-08-20", "groceries")
    row(db, acc, "debit", 400, "2026-10-27", "groceries")  # after the range
    row(db, acc, "debit", 800, "2026-10-10", "groceries")
    months = monthly(client, "2026-08-15", "2026-10-26")
    assert [(m["month"], m["date_from"], m["date_to"]) for m in months] == [
        ("2026-08", "2026-08-15", "2026-08-31"), ("2026-09", "2026-09-01", "2026-09-30"),
        ("2026-10", "2026-10-01", "2026-10-26")]
    assert [m["spend_paise"] for m in months] == [200, 0, 800]


def test_a_month_equals_the_summary_of_the_same_days(client: TestClient, db: sqlite3.Connection) -> None:
    a, b = add_account(db), add_account(db, name="Test Savings Two")
    row(db, a, "debit", 1100, "2026-07-02", "groceries")
    row(db, a, "debit", 2300, "2026-07-31", "food")
    row(db, a, "debit", 900, "2026-08-01")  # untagged: still a spend
    row(db, a, "credit", 3000, "2026-08-15", "salary")
    row(db, a, "credit", 800, "2026-08-16", "refund")  # a refund is income
    row(db, a, "debit", 4100, "2026-08-20", "investments")
    row(db, a, "credit", 1200, "2026-08-21", "investments")  # taken out: neither income nor invested
    out = row(db, a, "debit", 5000, "2026-09-09", "groceries")  # a confirmed transfer is in no total
    back = row(db, b, "credit", 5000, "2026-09-09")
    add_link(db, a, b, 5000, out, back, status="confirmed")
    sug = row(db, a, "debit", 600, "2026-09-10", "groceries")  # a suggested one still counts
    sug2 = row(db, b, "credit", 600, "2026-09-10")
    add_link(db, a, b, 600, sug, sug2, status="suggested")
    months = monthly(client, "2026-07-01", "2026-10-26")
    assert len(months) == 4
    for m in months:
        s = summary(client, date_from=m["date_from"], date_to=m["date_to"])
        assert (m["spend_paise"], m["spend_count"]) == (s["expense"]["total_paise"], s["expense"]["count"]), m["month"]
        assert (m["income_paise"], m["income_count"]) == (s["income"]["total_paise"], s["income"]["count"]), m["month"]
        inv = s["investment"]["invested"]
        assert (m["invested_paise"], m["invested_count"]) == (inv["total_paise"], inv["count"]), m["month"]


def test_it_asks_for_both_dates_in_order_and_two_years_at_most(client: TestClient) -> None:
    def code(**p: str) -> tuple[int, Any]:
        r = client.get("/api/reports/monthly", params=p)
        return r.status_code, (r.json()["detail"]["code"] if r.status_code == 400 else None)

    assert code(date_from="2026-01-01")[0] == 422
    assert code(date_from="2026-03-01", date_to="2026-02-01") == (400, "bad_range")
    assert code(date_from="2024-10-01", date_to="2026-10-26") == (400, "range_too_long")
    assert code(date_from="2025-01-01", date_to="2026-12-31")[0] == 200
