"""`GET /api/transactions?kind=` lists the rows of one kind, by the rules the period summary uses: spend and income
are the rows its totals count, invest the investment category on either side, transfer what the totals leave out
(a confirmed transfer or a category left out of spend), and review the rows that still need a decision. Invented
data."""

import sqlite3
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.services import reports
from tests.api.test_reports_api import row, summary
from tests.repo.conftest import add_account, add_link

TODAY = date(2026, 10, 26)
PERIOD = {"date_from": "2026-10-01", "date_to": "2026-10-26"}


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reports, "today", lambda: TODAY)


def ids(client: TestClient, **params: str) -> set[int]:
    r = client.get("/api/transactions", params={**PERIOD, "limit": "500", **params})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] == len(body["items"])
    return {t["id"] for t in body["items"]}


@pytest.fixture
def rows(db: sqlite3.Connection) -> dict[str, int]:
    acc, other = add_account(db), add_account(db, name="Test Other Savings")
    r = {
        "grocery": row(db, acc, "debit", 1_000, "2026-10-02", "groceries"),
        "salary": row(db, acc, "credit", 90_000, "2026-10-03", "salary"),
        "invested": row(db, acc, "debit", 5_000, "2026-10-04", "investments"),
        "redeemed": row(db, acc, "credit", 1_200, "2026-10-05", "investments"),
        "cash": row(db, acc, "debit", 2_000, "2026-10-06", "cash_withdrawal"),
        "plain_debit": row(db, acc, "debit", 700, "2026-10-07"),
        "plain_credit": row(db, acc, "credit", 400, "2026-10-08"),
        "flagged": row(db, acc, "debit", 450, "2026-10-09", "groceries"),
        "out": row(db, acc, "debit", 10_000, "2026-10-10", "groceries", note="A"),
        "in": row(db, other, "credit", 10_000, "2026-10-10", note="B"),
        "held": row(db, acc, "debit", 3_000, "2026-10-11", "groceries", note="C"),
        "before": row(db, acc, "debit", 9_999, "2026-09-30", "groceries"),
    }
    db.execute('UPDATE "transaction" SET flags = ? WHERE id = ?', ('["balance-break"]', r["flagged"]))
    add_link(db, acc, other, 10_000, r["out"], r["in"], status="confirmed")
    add_link(db, acc, other, 3_000, r["held"], None, status="suggested")
    return r


def names(rows: dict[str, int], found: set[int]) -> set[str]:
    return {name for name, i in rows.items() if i in found}


def test_spend_is_the_debits_the_totals_count(client: TestClient, rows: dict[str, int]) -> None:
    assert names(rows, ids(client, kind="spend")) == {"grocery", "plain_debit", "flagged", "held"}


def test_income_is_the_credits_the_totals_count(client: TestClient, rows: dict[str, int]) -> None:
    assert names(rows, ids(client, kind="income")) == {"salary", "plain_credit"}


def test_invest_is_the_investment_category_on_either_side(client: TestClient, rows: dict[str, int]) -> None:
    assert names(rows, ids(client, kind="invest")) == {"invested", "redeemed"}


def test_transfer_is_what_the_totals_leave_out(client: TestClient, rows: dict[str, int]) -> None:
    assert names(rows, ids(client, kind="transfer")) == {"cash", "out", "in"}


def test_review_is_untagged_flagged_and_suggested_rows_that_are_not_confirmed(client: TestClient,
                                                                              rows: dict[str, int]) -> None:
    assert names(rows, ids(client, kind="review")) == {"plain_debit", "plain_credit", "flagged", "held"}


def test_every_row_is_in_exactly_one_of_the_four_kinds(client: TestClient, rows: dict[str, int]) -> None:
    every = ids(client)
    kinds = [ids(client, kind=k) for k in ("spend", "income", "invest", "transfer")]
    assert set().union(*kinds) == every
    assert sum(len(k) for k in kinds) == len(every)


def test_the_kinds_match_the_period_summary(client: TestClient, rows: dict[str, int]) -> None:
    s = summary(client, **PERIOD)
    assert len(ids(client, kind="spend")) == s["expense"]["count"]
    assert len(ids(client, kind="income")) == s["income"]["count"]
    assert len(ids(client, kind="invest")) == (
        s["investment"]["invested"]["count"] + s["investment"]["redeemed"]["count"])
    assert len(ids(client, kind="transfer")) == s["excluded"]["count"]


def test_a_kind_works_with_the_other_filters(client: TestClient, rows: dict[str, int]) -> None:
    assert names(rows, ids(client, kind="spend", category="groceries")) == {"grocery", "flagged", "held"}
    assert names(rows, ids(client, kind="review", direction="credit")) == {"plain_credit"}


def test_an_unknown_kind_is_refused(client: TestClient) -> None:
    assert client.get("/api/transactions", params={"kind": "other"}).status_code == 422
