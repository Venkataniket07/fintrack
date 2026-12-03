"""GET /api/reports/monthly: spends, income and invested for each month of a range. Invented data."""

import sqlite3
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.services import reports
from tests.api.test_reports_api import row, statement, summary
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


def test_a_month_equals_the_summary_of_the_same_days_for_every_account_scope(
        client: TestClient, db: sqlite3.Connection) -> None:
    """The Overview's hero is the summary of a month and its chart bar is `monthly` for the same days: they must
    agree for all accounts and for each account on its own, in figures and in statement coverage."""
    a = add_account(db)
    b = add_account(db, "current", "Test Current", "indian_bank")
    statement(db, a, "2026-08-01", "2026-10-20")
    statement(db, b, "2026-09-05", "2026-10-31")
    row(db, a, "credit", 90000, "2026-09-01", "salary")
    row(db, a, "debit", 3000, "2026-09-06", "groceries")
    row(db, b, "debit", 1500, "2026-09-07", "groceries")
    row(db, b, "debit", 2500, "2026-10-08")
    row(db, a, "debit", 8000, "2026-10-09", "investments")
    out = row(db, a, "debit", 7000, "2026-10-12", "groceries")  # a confirmed transfer leaves both accounts' totals
    back = row(db, b, "credit", 7000, "2026-10-12")
    add_link(db, a, b, 7000, out, back, status="confirmed")
    for scope in ({}, {"account_id": str(a)}, {"account_id": str(b)}):
        months = client.get("/api/reports/monthly", params={"date_from": "2026-08-01", "date_to": "2026-10-26", **scope})
        assert months.status_code == 200, months.text
        for m in months.json()["months"]:
            s = summary(client, date_from=m["date_from"], date_to=m["date_to"], **scope)
            where = (m["month"], scope)
            assert (m["spend_paise"], m["spend_count"]) == (s["expense"]["total_paise"], s["expense"]["count"]), where
            assert (m["income_paise"], m["income_count"]) == (s["income"]["total_paise"], s["income"]["count"]), where
            inv = s["investment"]["invested"]
            assert (m["invested_paise"], m["invested_count"]) == (inv["total_paise"], inv["count"]), where
            lacking: set[date] = set()  # a day counts as covered only when no statement account lacks it
            for acc in s["coverage"]:
                for gap in acc["missing"]:
                    day, last = date.fromisoformat(gap["date_from"]), date.fromisoformat(gap["date_to"])
                    while day <= last:
                        lacking.add(day)
                        day = date.fromordinal(day.toordinal() + 1)
            assert m["covered_days"] == m["days"] - len(lacking), where


def test_a_month_splits_its_figures_by_account_and_leaves_out_an_account_with_none(
        client: TestClient, db: sqlite3.Connection) -> None:
    a = add_account(db, name="Test Savings")
    b = add_account(db, name="Test Credit Card", kind="credit_card")
    c = add_account(db, name="Test Wallet")
    row(db, a, "debit", 1000, "2026-09-03", "groceries")
    row(db, b, "debit", 2500, "2026-09-04", "groceries")
    row(db, a, "credit", 50000, "2026-09-30", "salary")
    row(db, b, "debit", 7000, "2026-09-12", "investments")
    row(db, c, "debit", 300, "2026-08-12", "groceries")
    months = monthly(client, "2026-08-01", "2026-10-26")
    by_month = {m["month"]: m["accounts"] for m in months}
    assert by_month["2026-09"] == [
        {"account_id": a, "name": "Test Savings", "spend_paise": 1000, "income_paise": 50000, "invested_paise": 0},
        {"account_id": b, "name": "Test Credit Card", "spend_paise": 2500, "income_paise": 0, "invested_paise": 7000},
    ]
    assert by_month["2026-08"] == [
        {"account_id": c, "name": "Test Wallet", "spend_paise": 300, "income_paise": 0, "invested_paise": 0}]
    assert by_month["2026-10"] == []


def test_the_accounts_of_a_month_add_up_to_the_month_and_follow_its_rules(
        client: TestClient, db: sqlite3.Connection) -> None:
    a, b = add_account(db), add_account(db, name="Test Savings Two")
    row(db, a, "debit", 900, "2026-09-01")
    row(db, b, "debit", 1100, "2026-09-02", "groceries")
    out = row(db, a, "debit", 5000, "2026-09-09", "groceries")  # a confirmed transfer is in no account's figure
    back = row(db, b, "credit", 5000, "2026-09-09")
    add_link(db, a, b, 5000, out, back, status="confirmed")
    row(db, a, "credit", 1200, "2026-09-21", "investments")  # taken out: neither income nor invested
    (month,) = monthly(client, "2026-09-01", "2026-09-30")
    for side in ("spend_paise", "income_paise", "invested_paise"):
        assert sum(x[side] for x in month["accounts"]) == month[side], side
    assert [(x["spend_paise"], x["income_paise"]) for x in month["accounts"]] == [(900, 0), (1100, 0)]


def test_it_asks_for_both_dates_in_order_and_two_years_at_most(client: TestClient) -> None:
    def code(**p: str) -> tuple[int, Any]:
        r = client.get("/api/reports/monthly", params=p)
        return r.status_code, (r.json()["detail"]["code"] if r.status_code == 400 else None)

    assert code(date_from="2026-01-01")[0] == 422
    assert code(date_from="2026-03-01", date_to="2026-02-01") == (400, "bad_range")
    assert code(date_from="2024-10-01", date_to="2026-10-26") == (400, "range_too_long")
    assert code(date_from="2025-01-01", date_to="2026-12-31")[0] == 200


# Statement coverage of each month: a month with no statement is not a month with no spending.

def cover(client: TestClient, date_from: str, date_to: str, **params: Any) -> list[tuple[str, int, int, str]]:
    r = client.get("/api/reports/monthly", params={"date_from": date_from, "date_to": date_to, **params})
    assert r.status_code == 200, r.text
    return [(m["month"], m["days"], m["covered_days"], m["coverage"]) for m in r.json()["months"]]


def test_a_month_with_no_statement_is_none_a_quiet_covered_month_is_full(
        client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    statement(db, acc, "2026-09-01", "2026-09-30")  # September held no spending: a real zero
    assert cover(client, "2026-08-01", "2026-09-30") == [("2026-08", 31, 0, "none"), ("2026-09", 30, 30, "full")]
    assert [m["spend_paise"] for m in client.get(
        "/api/reports/monthly", params={"date_from": "2026-08-01", "date_to": "2026-09-30"}).json()["months"]] == [0, 0]


def test_a_statement_that_ends_inside_a_month_makes_it_partial(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    statement(db, acc, "2026-09-01", "2026-10-20")
    assert cover(client, "2026-09-01", "2026-10-26") == [("2026-09", 30, 30, "full"), ("2026-10", 26, 20, "partial")]


def test_a_range_that_cuts_a_month_short_counts_only_its_days(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    statement(db, acc, "2026-09-01", "2026-09-30")
    assert cover(client, "2026-09-10", "2026-10-05") == [("2026-09", 21, 21, "full"), ("2026-10", 5, 0, "none")]


def test_overlapping_statements_are_not_counted_twice(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    statement(db, acc, "2026-09-01", "2026-09-20")
    statement(db, acc, "2026-09-15", "2026-09-30")
    assert cover(client, "2026-09-01", "2026-09-30") == [("2026-09", 30, 30, "full")]


def test_a_gap_between_statements_makes_the_month_partial(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    first = statement(db, acc, "2026-09-01", "2026-09-10")
    second = statement(db, acc, "2026-09-21", "2026-09-30")
    for imp, opening, closing in ((first, 100, 200), (second, 500, 600)):
        db.execute('UPDATE "import" SET footer_opening_paise = ?, footer_closing_paise = ? WHERE id = ?',
                   (opening, closing, imp))
    assert cover(client, "2026-09-01", "2026-09-30") == [("2026-09", 30, 20, "partial")]


def test_one_account_without_a_statement_makes_the_month_partial_and_filtering_to_the_other_makes_it_full(
        client: TestClient, db: sqlite3.Connection) -> None:
    a = add_account(db)
    b = add_account(db, "current", "Test Current", "indian_bank")
    statement(db, a, "2026-09-01", "2026-09-30")
    assert cover(client, "2026-09-01", "2026-09-30") == [("2026-09", 30, 0, "partial")]
    assert cover(client, "2026-09-01", "2026-09-30", account_id=a) == [("2026-09", 30, 30, "full")]
    assert cover(client, "2026-09-01", "2026-09-30", account_id=b) == [("2026-09", 30, 0, "none")]


def test_an_account_whose_statements_start_later_is_missing_the_months_before(
        client: TestClient, db: sqlite3.Connection) -> None:
    a = add_account(db)
    b = add_account(db, "current", "Test Current", "indian_bank")
    statement(db, a, "2026-08-01", "2026-09-30")
    statement(db, b, "2026-09-01", "2026-09-30")
    assert cover(client, "2026-08-01", "2026-09-30") == [("2026-08", 31, 0, "partial"), ("2026-09", 30, 30, "full")]


def test_no_statement_account_means_nothing_is_covered(client: TestClient, db: sqlite3.Connection) -> None:
    assert cover(client, "2026-09-01", "2026-09-30") == [("2026-09", 30, 0, "none")]
    add_account(db, "cash", "Test Cash", None)  # a cash account has no statement to miss
    assert cover(client, "2026-09-01", "2026-09-30") == [("2026-09", 30, 0, "none")]


def test_a_month_agrees_with_the_summary_coverage_of_the_same_days(client: TestClient, db: sqlite3.Connection) -> None:
    a = add_account(db)
    b = add_account(db, "current", "Test Current", "indian_bank")
    statement(db, a, "2026-10-01", "2026-10-20")
    statement(db, b, "2026-10-05", "2026-10-31")
    (m,) = [m for m in client.get("/api/reports/monthly", params={"date_from": "2026-10-01", "date_to": "2026-10-26"})
            .json()["months"]]
    lacking: set[str] = set()
    for acc in summary(client, date_from="2026-10-01", date_to="2026-10-26")["coverage"]:
        for gap in acc["missing"]:
            lacking.update(f"2026-10-{d:02d}" for d in range(int(gap["date_from"][-2:]), int(gap["date_to"][-2:]) + 1))
    assert m["covered_days"] == m["days"] - len(lacking) and m["coverage"] == "partial"


def test_the_number_of_queries_does_not_grow_with_the_months_or_the_accounts(db: sqlite3.Connection) -> None:
    def queries(date_from: date, date_to: date) -> int:
        seen: list[str] = []
        db.set_trace_callback(seen.append)
        try:
            reports.monthly(db, date_from, date_to)
        finally:
            db.set_trace_callback(None)
        return len(seen)

    first = add_account(db)
    statement(db, first, "2026-09-01", "2026-09-30")
    reports.monthly(db, date(2026, 9, 1), date(2026, 9, 30))  # the rules are read once and kept: not what is counted
    one_account_one_month = queries(date(2026, 9, 1), date(2026, 9, 30))
    for n in range(4):
        other = add_account(db, "current", f"Test Current {n}", "indian_bank")
        statement(db, other, "2025-01-01", "2026-09-30")
        row(db, other, "debit", 100, "2026-02-10", "groceries")
    assert queries(date(2024, 10, 1), date(2026, 9, 30)) == one_account_one_month  # five accounts, 24 months
