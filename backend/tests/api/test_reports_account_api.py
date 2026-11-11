"""The account filter of GET /api/reports/summary and /monthly. Invented data."""

import sqlite3
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.services import reports
from tests.api.test_reports_api import lines, row, statement, summary
from tests.repo.conftest import add_account, add_link

TODAY = date(2026, 10, 26)


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reports, "today", lambda: TODAY)


def two_accounts(db: sqlite3.Connection) -> tuple[int, int]:
    a = add_account(db, name="Test Savings")
    b = add_account(db, kind="credit_card", name="Test Card")
    row(db, a, "debit", 1000, "2026-10-05", "groceries")
    row(db, a, "credit", 50000, "2026-10-06", "salary")
    row(db, b, "debit", 400, "2026-10-07", "groceries")
    row(db, b, "debit", 7000, "2026-10-08", "investments")
    return a, b


def test_the_summary_counts_only_the_rows_of_the_account_asked_for(client: TestClient, db: sqlite3.Connection) -> None:
    a, b = two_accounts(db)
    both = summary(client)
    assert lines(both["expense"])["groceries"] == (2, 1400)
    only_a = summary(client, account_id=str(a))
    assert lines(only_a["expense"]) == {"groceries": (1, 1000)}
    assert only_a["income"]["total_paise"] == 50000
    assert only_a["investment"]["invested"]["total_paise"] == 0
    only_b = summary(client, account_id=str(b))
    assert lines(only_b["expense"]) == {"groceries": (1, 400)}
    assert only_b["income"]["total_paise"] == 0
    assert only_b["investment"]["invested"]["total_paise"] == 7000


def test_an_account_filter_leaves_out_the_other_accounts_statements_and_pending_transfers(
        client: TestClient, db: sqlite3.Connection) -> None:
    a, b = two_accounts(db)
    statement(db, a, "2026-10-01", "2026-10-31")
    out = row(db, a, "debit", 9000, "2026-10-10")
    into = row(db, b, "credit", 9000, "2026-10-10")
    add_link(db, a, b, 9000, debit_txn=out, credit_txn=into)
    only_a = summary(client, account_id=str(a))
    assert [c["account_id"] for c in only_a["coverage"]] == [a]
    assert only_a["pending"]["count"] == 1  # the link has a leg in the account
    other = add_account(db, name="Test Other")
    assert summary(client, account_id=str(other))["pending"]["count"] == 0


def test_an_account_that_is_not_there_is_refused(client: TestClient) -> None:
    r = client.get("/api/reports/summary", params={"account_id": "999"})
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "no_account"
    r = client.get("/api/reports/monthly", params={"date_from": "2026-10-01", "date_to": "2026-10-31", "account_id": "999"})
    assert r.status_code == 400


def test_the_months_of_an_account_equal_its_summary(client: TestClient, db: sqlite3.Connection) -> None:
    _, b = two_accounts(db)
    got = client.get("/api/reports/monthly", params={"date_from": "2026-10-01", "date_to": "2026-10-26", "account_id": str(b)})
    assert got.status_code == 200
    m = got.json()["months"][0]
    assert (m["spend_paise"], m["income_paise"], m["invested_paise"]) == (400, 0, 7000)
    assert [x["account_id"] for x in m["accounts"]] == [b]
