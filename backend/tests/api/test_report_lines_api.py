"""The rows behind each line of the period summary can be listed (task R.5): `GET /api/transactions` with the
line's category (or uncategorised), side and `transfer=not_confirmed`, or `transfer=confirmed` for the confirmed
transfers line, gives exactly the line's rows. Invented data."""

import sqlite3
from datetime import date
from typing import Any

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


def rows(client: TestClient, **params: str) -> tuple[int, int]:
    """How many rows match, and their amounts added up."""
    r = client.get("/api/transactions", params={**PERIOD, "limit": "500", **params})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] == len(body["items"])  # all on one page
    return body["total"], sum(t["amount_paise"] for t in body["items"])


def line_filter(key: str | None, direction: str | None) -> dict[str, str]:
    f = {"transfer": "not_confirmed"}
    f.update({"uncategorised": "true"} if key is None else {"category": key})
    if direction is not None:
        f["direction"] = direction
    return f


@pytest.fixture
def period(db: sqlite3.Connection) -> None:
    """A month with every kind of line: categorised and not, both sides, investment both ways, a category left
    out of spend, a confirmed and a suggested transfer, and a row outside the period."""
    acc, other = add_account(db), add_account(db, name="Test Other Savings")
    row(db, acc, "debit", 1_000, "2026-10-02", "groceries")
    row(db, acc, "debit", 2_500, "2026-10-03", "groceries")
    row(db, acc, "credit", 300, "2026-10-04", "groceries")  # a friend paid their share: an income line
    row(db, acc, "credit", 90_000, "2026-10-05", "salary")
    row(db, acc, "debit", 700, "2026-10-06")  # uncategorised, both sides
    row(db, acc, "credit", 400, "2026-10-07")
    row(db, acc, "debit", 5_000, "2026-10-08", "investments")
    row(db, acc, "credit", 1_200, "2026-10-09", "investments")
    row(db, acc, "debit", 2_000, "2026-10-10", "cash_withdrawal")  # left out of spend
    out = row(db, acc, "debit", 10_000, "2026-10-11", "groceries", note="A")  # in a confirmed transfer
    into = row(db, other, "credit", 10_000, "2026-10-11", note="B")
    add_link(db, acc, other, 10_000, out, into, status="confirmed")
    held = row(db, acc, "debit", 3_000, "2026-10-12", "groceries", note="C")  # suggested: still counted
    add_link(db, acc, other, 3_000, held, None, status="suggested")
    row(db, acc, "debit", 9_999, "2026-09-30", "groceries")  # before the period


@pytest.mark.usefixtures("period")
def test_each_total_line_lists_exactly_its_rows(client: TestClient) -> None:
    s = summary(client, **PERIOD)
    groups: list[tuple[dict[str, Any], str]] = [
        (s["expense"], "debit"), (s["income"], "credit"),
        (s["investment"]["invested"], "debit"), (s["investment"]["redeemed"], "credit")]
    checked = 0
    for group, side in groups:
        for ln in group["lines"]:
            assert rows(client, **line_filter(ln["key"], side)) == (ln["count"], ln["amount_paise"]), ln
            checked += 1
    assert checked == 7  # groceries, uncategorised (both sides), groceries share, salary, investments in and out


@pytest.mark.usefixtures("period")
def test_each_left_out_line_lists_exactly_its_rows(client: TestClient) -> None:
    lines = summary(client, **PERIOD)["excluded"]["lines"]
    assert [ln["reason"] for ln in lines] == ["confirmed_transfer", "category"]
    for ln in lines:
        f = {"transfer": "confirmed"} if ln["reason"] == "confirmed_transfer" else line_filter(ln["key"], None)
        assert rows(client, **f) == (ln["count"], ln["debit_paise"] + ln["credit_paise"]), ln


@pytest.mark.usefixtures("period")
def test_the_lines_together_hold_every_row_of_the_period_once(client: TestClient) -> None:
    s = summary(client, **PERIOD)
    in_lines = (s["expense"]["count"] + s["income"]["count"] + s["investment"]["invested"]["count"]
                + s["investment"]["redeemed"]["count"] + s["excluded"]["count"])
    assert in_lines == rows(client)[0] == 12


def test_direction_alone_keeps_one_side(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    row(db, acc, "debit", 100, "2026-10-02")
    row(db, acc, "credit", 200, "2026-10-03")
    assert rows(client, direction="debit") == (1, 100)
    assert rows(client, direction="credit") == (1, 200)
    assert client.get("/api/transactions", params={"direction": "both"}).status_code == 422
