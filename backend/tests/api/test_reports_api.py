"""GET /api/reports/summary: totals by kind, what is excluded, what is pending, coverage. Invented data."""

import sqlite3
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.services import reports
from tests.api.test_transactions_api import error
from tests.repo.conftest import NOW, add_account, add_import, add_link, add_party, add_txn, attach, count

TODAY = date(2026, 10, 26)


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reports, "today", lambda: TODAY)


def row(db: sqlite3.Connection, account: int, direction: str, amount: int, date: str = "2026-10-05",
        category: str | None = None, note: str = "") -> int:
    t = add_txn(db, account, direction, amount, date, balance=None, narration=f"UPI-TEST MERCHANT {note}{amount}{date}")
    if category is not None:
        db.execute('UPDATE "transaction" SET category_key = ?, category_source = ? WHERE id = ?', (category, "rule", t))
    return t


def statement(db: sqlite3.Connection, account: int, start: str, end: str) -> int:
    imp = add_import(db, account)
    db.execute('UPDATE "import" SET period_from = ?, period_to = ? WHERE id = ?', (start, end, imp))
    return imp


def summary(client: TestClient, **params: str) -> dict[str, Any]:
    r = client.get("/api/reports/summary", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def lines(group: dict[str, Any]) -> dict[str | None, tuple[int, int]]:
    return {ln["key"]: (ln["count"], ln["amount_paise"]) for ln in group["lines"]}


def test_every_route_needs_a_session(anon: TestClient) -> None:
    assert anon.get("/api/reports/summary").status_code == 401


def test_the_default_period_is_this_month_to_date(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    row(db, acc, "debit", 100, "2026-09-30", "groceries")
    row(db, acc, "debit", 200, "2026-10-01", "groceries")
    row(db, acc, "debit", 400, "2026-10-26", "groceries")
    row(db, acc, "debit", 800, "2026-10-27", "groceries")
    body = summary(client)
    assert body["date_from"] == "2026-10-01" and body["date_to"] == "2026-10-26"
    assert body["expense"]["total_paise"] == 600 and body["expense"]["count"] == 2


def test_an_explicit_period_includes_both_end_dates(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    for d in ("2026-07-31", "2026-08-01", "2026-08-31", "2026-09-01"):
        row(db, acc, "debit", 100, d)
    body = summary(client, date_from="2026-08-01", date_to="2026-08-31")
    assert body["expense"]["count"] == 2


def test_a_start_after_the_end_is_refused(client: TestClient) -> None:
    r = client.get("/api/reports/summary", params={"date_from": "2026-10-05", "date_to": "2026-10-04"})
    assert r.status_code == 400 and error(r)["code"] == "bad_range"


def test_one_date_without_the_other_is_refused(client: TestClient) -> None:
    for params in ({"date_from": "2026-10-05"}, {"date_to": "2026-10-05"}):
        r = client.get("/api/reports/summary", params=params)
        assert r.status_code == 400 and error(r)["code"] == "bad_range"


@pytest.mark.parametrize("start, last_ok, first_refused", [
    ("2025-11-01", "2026-10-31", "2026-11-01"),
    ("2023-03-01", "2024-02-29", "2024-03-01"),  # a leap day inside the year
    ("2024-03-01", "2025-02-28", "2025-03-01"),
    ("2024-02-29", "2025-02-27", "2025-02-28"),  # a leap-day start: one year later is 28 Feb
])
def test_a_range_of_a_year_minus_a_day_is_accepted_and_a_year_is_not(client: TestClient, start: str, last_ok: str,
                                                                    first_refused: str) -> None:
    assert client.get("/api/reports/summary", params={"date_from": start, "date_to": last_ok}).status_code == 200
    r = client.get("/api/reports/summary", params={"date_from": start, "date_to": first_refused})
    assert r.status_code == 400 and error(r)["code"] == "range_too_long"


def test_a_malformed_date_is_refused(client: TestClient) -> None:
    assert client.get("/api/reports/summary", params={"date_from": "5/10/2026", "date_to": "2026-10-06"}).status_code == 422


def test_expense_income_and_investment_are_separate_totals(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    row(db, acc, "debit", 30000, category="groceries")
    row(db, acc, "debit", 20000, category="groceries")
    row(db, acc, "debit", 5000, category="food_dining")
    row(db, acc, "credit", 900000, category="salary")
    row(db, acc, "credit", 700, category="interest")
    row(db, acc, "debit", 100000, category="investments")
    row(db, acc, "credit", 40000, category="investments")
    body = summary(client)
    assert (body["expense"]["total_paise"], body["expense"]["count"]) == (55000, 3)
    assert lines(body["expense"]) == {"groceries": (2, 50000), "food_dining": (1, 5000)}
    assert (body["income"]["total_paise"], body["income"]["count"]) == (900700, 2)
    assert lines(body["income"]) == {"salary": (1, 900000), "interest": (1, 700)}
    inv = body["investment"]
    assert (inv["invested"]["total_paise"], inv["redeemed"]["total_paise"]) == (100000, 40000)
    assert lines(inv["invested"]) == {"investments": (1, 100000)} and lines(inv["redeemed"]) == {"investments": (1, 40000)}


def test_lines_carry_the_category_label_and_are_largest_first(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    row(db, acc, "debit", 100, category="food_dining")
    row(db, acc, "debit", 900, category="groceries")
    got = summary(client)["expense"]["lines"]
    assert [(ln["key"], ln["label"]) for ln in got] == [("groceries", "Grocery"), ("food_dining", "Food and drinks")]


def test_a_row_with_no_category_is_untagged_on_its_side(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    row(db, acc, "debit", 300)
    row(db, acc, "credit", 500)
    body = summary(client)
    assert lines(body["expense"]) == {None: (1, 300)} and lines(body["income"]) == {None: (1, 500)}
    assert body["expense"]["lines"][0]["label"] == "Untagged"


def test_uncategorised_is_listed_last(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    row(db, acc, "debit", 900)
    row(db, acc, "debit", 100, category="groceries")
    assert [ln["key"] for ln in summary(client)["expense"]["lines"]] == ["groceries", None]


def test_a_refund_is_income_and_is_not_netted_against_spend(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    row(db, acc, "debit", 50000, category="shopping")
    row(db, acc, "credit", 20000, category="refund")
    body = summary(client)
    assert body["expense"]["total_paise"] == 50000
    assert lines(body["income"]) == {"refund": (1, 20000)}


def test_an_empty_period_has_zero_totals_and_no_lines(client: TestClient, db: sqlite3.Connection) -> None:
    add_account(db)
    body = summary(client)
    assert body["income"] == {"total_paise": 0, "count": 0, "lines": []}
    assert body["expense"] == {"total_paise": 0, "count": 0, "lines": []}
    assert body["investment"]["invested"]["total_paise"] == 0 and body["investment"]["redeemed"]["total_paise"] == 0
    assert body["excluded"] == {"count": 0, "debit_paise": 0, "credit_paise": 0, "lines": []}
    assert body["pending"] == {"count": 0, "amount_paise": 0}


def test_a_category_no_longer_in_the_file_is_listed_apart_under_its_key(client: TestClient,
                                                                        db: sqlite3.Connection) -> None:
    acc = add_account(db)
    row(db, acc, "debit", 700, category="retired_key")
    body = summary(client)
    assert body["expense"]["lines"] == []
    ln = body["unknown_category"][0]
    assert (ln["key"], ln["label"], ln["debit_paise"]) == ("retired_key", "retired_key", 700)


def test_every_row_of_the_period_is_in_exactly_one_line(client: TestClient, db: sqlite3.Connection) -> None:
    a, b = add_account(db), add_account(db, "current", "Test Current", "indian_bank")
    row(db, a, "debit", 1000, category="groceries")
    row(db, a, "debit", 1100)
    row(db, a, "credit", 1200, category="salary")
    row(db, a, "credit", 1300)
    row(db, a, "debit", 1400, category="investments")
    row(db, a, "credit", 1500, category="investments")
    row(db, a, "debit", 1600, category="cash_withdrawal")
    row(db, b, "debit", 1700)
    row(db, b, "credit", 1800)
    d, c = row(db, a, "debit", 2500, note="x"), row(db, b, "credit", 2500, note="y")
    add_link(db, a, b, 2500, d, c, "confirmed")
    row(db, a, "debit", 9999, "2026-09-01")  # outside the period
    body = summary(client)
    inv = body["investment"]
    groups = (body["income"], body["expense"], inv["invested"], inv["redeemed"])
    in_groups = sum(g["count"] for g in groups)
    assert in_groups + body["excluded"]["count"] == 11
    assert sum(ln["count"] for g in groups for ln in g["lines"]) == in_groups
    assert sum(ln["count"] for ln in body["excluded"]["lines"]) == body["excluded"]["count"]


def test_exclude_from_spend_categories_are_shown_as_excluded(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    row(db, acc, "debit", 40000, category="cash_withdrawal")
    row(db, acc, "credit", 9000, category="cash_deposit")
    row(db, acc, "debit", 300, category="tax_tds")
    row(db, acc, "debit", 1000, category="groceries")
    body = summary(client)
    assert body["expense"]["total_paise"] == 1000 and body["income"]["total_paise"] == 0
    ex = body["excluded"]
    assert (ex["count"], ex["debit_paise"], ex["credit_paise"]) == (3, 40300, 9000)
    by_key = {ln["key"]: ln for ln in ex["lines"]}
    assert by_key["cash_withdrawal"] == {"reason": "category", "key": "cash_withdrawal", "label": "Cash withdrawal",
                                         "count": 1, "debit_paise": 40000, "credit_paise": 0}
    assert by_key["cash_deposit"]["credit_paise"] == 9000 and by_key["tax_tds"]["debit_paise"] == 300


def test_confirming_a_link_moves_its_amount_to_excluded_and_changes_nothing_else(client: TestClient,
                                                                               db: sqlite3.Connection) -> None:
    a, b = add_account(db), add_account(db, "current", "Test Current", "indian_bank")
    d = row(db, a, "debit", 250000, note="out")
    c = row(db, b, "credit", 250000, note="in")
    row(db, a, "debit", 3000, category="groceries")
    row(db, b, "credit", 7000, category="salary")
    link = add_link(db, a, b, 250000, d, c, "suggested")
    before = summary(client)
    assert before["expense"]["total_paise"] == 253000 and before["income"]["total_paise"] == 257000
    assert before["pending"] == {"count": 1, "amount_paise": 250000}
    assert before["excluded"]["count"] == 0
    db.execute("UPDATE transfer_link SET status = 'confirmed', decided_at = ? WHERE id = ?", (NOW, link))
    after = summary(client)
    assert after["expense"]["total_paise"] == 3000 and after["income"]["total_paise"] == 7000
    assert after["excluded"]["debit_paise"] == 250000 and after["excluded"]["credit_paise"] == 250000
    assert after["excluded"]["lines"] == [{"reason": "confirmed_transfer", "key": None, "label": "Confirmed transfers",
                                           "count": 2, "debit_paise": 250000, "credit_paise": 250000}]
    assert after["pending"] == {"count": 0, "amount_paise": 0}
    assert after["investment"] == before["investment"]
    assert lines(after["expense"]) == {"groceries": (1, 3000)} and lines(after["income"]) == {"salary": (1, 7000)}


def test_a_confirmed_row_that_is_also_an_excluded_category_is_counted_once(client: TestClient,
                                                                         db: sqlite3.Connection) -> None:
    a, b = add_account(db), add_account(db, "current", "Test Current", "indian_bank")
    d = row(db, a, "debit", 5000, category="cash_withdrawal", note="out")
    c = row(db, b, "credit", 5000, note="in")
    add_link(db, a, b, 5000, d, c, "confirmed")
    ex = summary(client)["excluded"]
    assert ex["count"] == 2 and len(ex["lines"]) == 1 and ex["lines"][0]["reason"] == "confirmed_transfer"


def test_a_one_sided_confirmed_link_excludes_its_row(client: TestClient, db: sqlite3.Connection) -> None:
    sav = add_account(db)
    dep = add_account(db, "deposit", "Test Deposit", "sbi", parent=sav)
    d = row(db, sav, "debit", 500000, note="sweep")
    add_link(db, sav, dep, 500000, d, None, "confirmed")
    body = summary(client)
    assert body["expense"]["total_paise"] == 0 and body["excluded"]["debit_paise"] == 500000


def test_rejected_links_exclude_nothing(client: TestClient, db: sqlite3.Connection) -> None:
    a, b = add_account(db), add_account(db, "current", "Test Current", "indian_bank")
    d, c = row(db, a, "debit", 100, note="out"), row(db, b, "credit", 100, note="in")
    add_link(db, a, b, 100, d, c, "rejected")
    body = summary(client)
    assert body["expense"]["total_paise"] == 100 and body["income"]["total_paise"] == 100
    assert body["excluded"]["count"] == 0 and body["pending"]["count"] == 0


def test_suggested_links_in_the_period_are_pending_but_still_in_the_totals(client: TestClient,
                                                                         db: sqlite3.Connection) -> None:
    a, b = add_account(db), add_account(db, "current", "Test Current", "indian_bank")
    d1, c1 = row(db, a, "debit", 1000, note="1"), row(db, b, "credit", 1000, note="1")
    d2, c2 = row(db, a, "debit", 2000, note="2"), row(db, b, "credit", 2000, note="2")
    add_link(db, a, b, 1000, d1, c1, "suggested")
    add_link(db, a, b, 2000, d2, c2, "suggested")
    body = summary(client)
    assert body["pending"] == {"count": 2, "amount_paise": 3000}
    assert body["expense"]["total_paise"] == 3000 and body["income"]["total_paise"] == 3000


def test_a_suggestion_counts_when_either_leg_is_in_the_period(client: TestClient, db: sqlite3.Connection) -> None:
    a, b = add_account(db), add_account(db, "current", "Test Current", "indian_bank")
    d, c = row(db, a, "debit", 1000, "2026-09-30", note="1"), row(db, b, "credit", 1000, "2026-10-02", note="1")
    add_link(db, a, b, 1000, d, c, "suggested")
    assert summary(client)["pending"] == {"count": 1, "amount_paise": 1000}
    assert summary(client, date_from="2026-08-01", date_to="2026-08-31")["pending"] == {"count": 0, "amount_paise": 0}


def test_a_line_says_how_much_of_it_is_a_suggested_transfer_on_its_own_side(client: TestClient,
                                                                          db: sqlite3.Connection) -> None:
    a, b = add_account(db), add_account(db, "current", "Test Current", "indian_bank")
    d1, c1 = row(db, a, "debit", 1000, category="groceries", note="1"), row(db, b, "credit", 1000, note="1")
    d2, c2 = row(db, a, "debit", 2000, category="groceries", note="2"), row(db, b, "credit", 2000, note="2")
    row(db, a, "debit", 500, category="groceries", note="3")
    add_link(db, a, b, 1000, d1, c1, "suggested")
    add_link(db, a, b, 2000, d2, c2, "suggested")
    body = summary(client)
    spend = {ln["key"]: ln for ln in body["expense"]["lines"]}
    assert (spend["groceries"]["count"], spend["groceries"]["amount_paise"]) == (3, 3500)
    assert (spend["groceries"]["pending_count"], spend["groceries"]["pending_paise"]) == (2, 3000)
    income = body["income"]["lines"]
    assert [(ln["key"], ln["pending_count"], ln["pending_paise"]) for ln in income] == [(None, 2, 3000)]
    assert body["expense"]["total_paise"] == 3500 and body["income"]["total_paise"] == 3000


def test_only_a_suggested_link_counts_as_a_transfer_that_waits(client: TestClient, db: sqlite3.Connection) -> None:
    a, b = add_account(db), add_account(db, "current", "Test Current", "indian_bank")
    d1, c1 = row(db, a, "debit", 100, category="groceries", note="1"), row(db, b, "credit", 100, note="1")
    d2, c2 = row(db, a, "debit", 200, category="groceries", note="2"), row(db, b, "credit", 200, note="2")
    add_link(db, a, b, 100, d1, c1, "rejected")
    add_link(db, a, b, 200, d2, c2, "confirmed")
    line = summary(client)["expense"]["lines"][0]
    assert (line["amount_paise"], line["pending_count"], line["pending_paise"]) == (100, 0, 0)


def test_a_suggested_transfer_in_a_category_left_out_of_spend_is_not_on_a_line(client: TestClient,
                                                                             db: sqlite3.Connection) -> None:
    a, b = add_account(db), add_account(db, "current", "Test Current", "indian_bank")
    d, c = row(db, a, "debit", 700, category="self_transfer", note="1"), row(db, b, "credit", 700, note="1")
    add_link(db, a, b, 700, d, c, "suggested")
    body = summary(client)
    assert body["expense"]["lines"] == []
    assert body["pending"] == {"count": 1, "amount_paise": 700}


def test_a_line_of_money_put_into_investments_says_it_too(client: TestClient, db: sqlite3.Connection) -> None:
    a, b = add_account(db), add_account(db, "current", "Test Current", "indian_bank")
    d, c = row(db, a, "debit", 900, category="investments", note="1"), row(db, b, "credit", 900, note="1")
    add_link(db, a, b, 900, d, c, "suggested")
    line = summary(client)["investment"]["invested"]["lines"][0]
    assert (line["amount_paise"], line["pending_count"], line["pending_paise"]) == (900, 1, 900)


def test_no_imports_means_no_data(client: TestClient, db: sqlite3.Connection) -> None:
    add_account(db)
    assert summary(client)["has_imports"] is False


def test_an_undone_import_is_no_data(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    imp = statement(db, acc, "2026-10-01", "2026-10-20")
    db.execute('UPDATE "import" SET status = ?, undone_at = ? WHERE id = ?', ("undone", NOW, imp))
    assert summary(client)["has_imports"] is False


def test_dates_after_the_last_statement_are_reported_with_the_last_covered_date(client: TestClient,
                                                                              db: sqlite3.Connection) -> None:
    acc = add_account(db)
    statement(db, acc, "2026-09-01", "2026-10-20")
    body = summary(client)
    assert body["has_imports"] is True
    assert body["coverage"] == [{"account_id": acc, "account_name": "Test Savings", "last_covered": "2026-10-20",
                                 "missing": [{"date_from": "2026-10-21", "date_to": "2026-10-26"}]}]


def test_a_missing_month_inside_the_period_shows_as_a_gap(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    first = statement(db, acc, "2026-07-01", "2026-07-31")
    second = statement(db, acc, "2026-09-01", "2026-09-30")
    for imp, opening, closing in ((first, 100, 200), (second, 500, 600)):
        db.execute('UPDATE "import" SET footer_opening_paise = ?, footer_closing_paise = ? WHERE id = ?',
                   (opening, closing, imp))
    (cov,) = summary(client, date_from="2026-07-01", date_to="2026-09-30")["coverage"]
    assert cov["missing"] == [{"date_from": "2026-08-01", "date_to": "2026-08-31"}] and cov["last_covered"] == "2026-09-30"


def test_a_fully_covered_period_has_no_missing_dates(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    statement(db, acc, "2026-10-01", "2026-10-31")
    (cov,) = summary(client)["coverage"]
    assert cov["missing"] == []


def test_an_account_with_no_import_is_missing_the_whole_period(client: TestClient, db: sqlite3.Connection) -> None:
    a = add_account(db)
    b = add_account(db, "current", "Test Current", "indian_bank")
    statement(db, a, "2026-10-01", "2026-10-31")
    cov = {c["account_id"]: c for c in summary(client)["coverage"]}
    assert cov[b]["last_covered"] is None
    assert cov[b]["missing"] == [{"date_from": "2026-10-01", "date_to": "2026-10-26"}]


def test_deposit_and_cash_accounts_have_no_statements_to_miss(client: TestClient, db: sqlite3.Connection) -> None:
    sav = add_account(db)
    add_account(db, "deposit", "Test Deposit", "sbi", parent=sav)
    add_account(db, "cash", "Test Cash", None)
    statement(db, sav, "2026-10-01", "2026-10-31")
    assert [c["account_id"] for c in summary(client)["coverage"]] == [sav]


def test_the_report_writes_nothing(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    t = row(db, acc, "debit", 100, category="groceries")
    imp = statement(db, acc, "2026-10-01", "2026-10-31")
    attach(db, imp, t)
    tables = ("transaction", "import", "transfer_link", "account")
    before = [count(db, n) for n in tables]
    summary(client)
    assert [count(db, n) for n in tables] == before


@pytest.mark.parametrize("key,label", [("apps_software", "Apps and software"), ("exam_fees", "Exam fees"),
                                       ("government_taxes", "Government and taxes")])
def test_a_category_set_by_hand_counts_in_spends(client: TestClient, db: sqlite3.Connection, key: str,
                                                 label: str) -> None:
    acc = add_account(db)
    t = row(db, acc, "debit", 700)
    assert client.patch(f"/api/transactions/{t}", json={"category_key": key}).status_code == 200
    got = summary(client)["expense"]
    assert got["total_paise"] == 700
    assert [(ln["key"], ln["label"], ln["count"]) for ln in got["lines"]] == [(key, label, 1)]


def test_rent_paid_is_a_spend_and_rent_received_is_income(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    paid = row(db, acc, "debit", 900)
    received = row(db, acc, "credit", 1500)
    assert client.patch(f"/api/transactions/{paid}", json={"category_key": "rent"}).status_code == 200
    assert client.patch(f"/api/transactions/{received}", json={"category_key": "rent_received"}).status_code == 200
    body = summary(client)
    assert (body["expense"]["total_paise"], body["income"]["total_paise"]) == (900, 1500)
    assert lines(body["expense"]) == {"rent": (1, 900)} and lines(body["income"]) == {"rent_received": (1, 1500)}
    assert body["expense"]["lines"][0]["label"] == body["income"]["lines"][0]["label"] == "Rent"


def test_a_credit_card_bill_counts_in_spends(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    row(db, acc, "debit", 25000, category="credit_card_payment")
    body = summary(client)
    assert body["expense"]["total_paise"] == 25000 and body["excluded"]["count"] == 0
    assert [(ln["key"], ln["label"]) for ln in body["expense"]["lines"]] == [
        ("credit_card_payment", "Credit card bill")]


def test_a_confirmed_transfer_stays_out_of_spends_whatever_its_category(client: TestClient,
                                                                       db: sqlite3.Connection) -> None:
    a, b = add_account(db), add_account(db, "current", "Test Current", "indian_bank")
    own = row(db, a, "debit", 5000, category="fund_transfers", note="own")
    back = row(db, b, "credit", 5000, note="back")
    add_link(db, a, b, 5000, own, back, "confirmed")
    other = row(db, a, "debit", 800, category="fund_transfers", note="other")
    body = summary(client)
    assert lines(body["expense"]) == {"fund_transfers": (1, 800)} and other
    assert body["excluded"]["lines"][0]["reason"] == "confirmed_transfer"


def payee_row(db: sqlite3.Connection, account: int, direction: str, amount: int, payee: int | None,
              date: str = "2026-10-05", category: str = "investments") -> int:
    t = row(db, account, direction, amount, date, category, note=str(payee))
    db.execute('UPDATE "transaction" SET party_id = ? WHERE id = ?', (payee, t))
    return t


def test_invested_is_also_given_by_payee_largest_first_with_the_rows_that_have_none_last(
        client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    fund = add_party(db, "Test Fund One", "institution")
    broker = add_party(db, "Test Broker Two", "institution")
    payee_row(db, acc, "debit", 10000, broker)
    payee_row(db, acc, "debit", 30000, fund)
    payee_row(db, acc, "debit", 20000, fund)
    payee_row(db, acc, "debit", 5000, None)
    body = summary(client)["investment"]["invested"]
    assert body["total_paise"] == 65000
    assert [(p["name"], p["count"], p["amount_paise"]) for p in body["payees"]] == [
        ("Test Fund One", 2, 50000), ("Test Broker Two", 1, 10000), (None, 1, 5000)]
    assert [p["party_id"] for p in body["payees"]] == [fund, broker, None]
    assert sum(p["amount_paise"] for p in body["payees"]) == body["total_paise"]
    assert sum(p["count"] for p in body["payees"]) == body["count"]


def test_payee_lines_hold_only_money_put_in_and_not_rows_left_out(client: TestClient, db: sqlite3.Connection) -> None:
    a, b = add_account(db), add_account(db, name="Test Savings Two")
    fund = add_party(db, "Test Fund One", "institution")
    payee_row(db, a, "debit", 10000, fund)
    payee_row(db, a, "credit", 4000, fund)  # money taken out is not put in
    out = payee_row(db, a, "debit", 7000, fund)  # a leg of a confirmed transfer is left out of every total
    back = row(db, b, "credit", 7000)
    add_link(db, a, b, 7000, out, back, status="confirmed")
    body = summary(client)["investment"]
    assert [(p["name"], p["amount_paise"]) for p in body["invested"]["payees"]] == [("Test Fund One", 10000)]
    assert body["invested"]["total_paise"] == 10000
    assert "payees" not in body["redeemed"]


# A key that categories.yaml no longer holds (renamed, removed, or the file failed to load) is not guessed at.
def test_a_row_whose_category_key_is_not_in_the_file_is_flagged_and_in_no_total(client: TestClient,
                                                                             db: sqlite3.Connection) -> None:
    acc = add_account(db)
    row(db, acc, "debit", 1000, category="groceries")
    row(db, acc, "debit", 40000, category="renamed_cash_withdrawal")
    row(db, acc, "credit", 9000, category="renamed_cash_deposit")
    body = summary(client)
    assert lines(body["expense"]) == {"groceries": (1, 1000)} and body["expense"]["total_paise"] == 1000
    assert body["income"]["count"] == 0 and body["excluded"]["count"] == 0
    assert body["unknown_category"] == [
        {"reason": "unknown_category", "key": "renamed_cash_withdrawal", "label": "renamed_cash_withdrawal",
         "count": 1, "debit_paise": 40000, "credit_paise": 0},
        {"reason": "unknown_category", "key": "renamed_cash_deposit", "label": "renamed_cash_deposit",
         "count": 1, "debit_paise": 0, "credit_paise": 9000},
    ]


def test_with_every_key_known_nothing_is_flagged(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    row(db, acc, "debit", 1000, category="groceries")
    row(db, acc, "debit", 500)  # no category is Untagged, not unknown
    body = summary(client)
    assert body["unknown_category"] == []
    assert lines(body["expense"]) == {"groceries": (1, 1000), None: (1, 500)}


def test_a_confirmed_transfer_row_with_an_unknown_key_is_counted_once_as_a_transfer(client: TestClient,
                                                                                 db: sqlite3.Connection) -> None:
    a, b = add_account(db), add_account(db, "current", "Test Current", "indian_bank")
    d = row(db, a, "debit", 5000, category="renamed_key", note="out")
    c = row(db, b, "credit", 5000, note="in")
    add_link(db, a, b, 5000, d, c, "confirmed")
    body = summary(client)
    assert [ln["reason"] for ln in body["excluded"]["lines"]] == ["confirmed_transfer"]
    assert body["unknown_category"] == []


def test_a_suggested_transfer_row_with_an_unknown_key_is_not_on_a_total_line(client: TestClient,
                                                                          db: sqlite3.Connection) -> None:
    a, b = add_account(db), add_account(db, "current", "Test Current", "indian_bank")
    d = row(db, a, "debit", 5000, category="renamed_key", note="out")
    c = row(db, b, "credit", 5000, note="in")
    add_link(db, a, b, 5000, d, c, "suggested")
    body = summary(client)
    assert body["expense"]["count"] == 0
    assert [(ln["key"], ln["count"]) for ln in body["unknown_category"]] == [("renamed_key", 1)]


def test_every_row_is_in_exactly_one_place_with_an_unknown_key(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    row(db, acc, "debit", 1000, category="groceries")
    row(db, acc, "credit", 2000, category="salary")
    row(db, acc, "debit", 300, category="cash_withdrawal")
    row(db, acc, "debit", 400, category="gone_a")
    row(db, acc, "debit", 500, category="gone_a")
    row(db, acc, "debit", 600, category="gone_b")
    body = summary(client)
    placed = (sum(ln["count"] for g in (body["income"], body["expense"]) for ln in g["lines"])
              + body["excluded"]["count"] + sum(ln["count"] for ln in body["unknown_category"]))
    assert placed == 6
    assert [(ln["key"], ln["count"], ln["debit_paise"]) for ln in body["unknown_category"]] == [
        ("gone_a", 2, 900), ("gone_b", 1, 600)]  # the larger amount first


def test_the_months_leave_an_unknown_key_out_as_the_summary_does(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    row(db, acc, "debit", 1000, category="groceries")
    row(db, acc, "debit", 40000, category="renamed_cash_withdrawal")
    months = client.get("/api/reports/monthly", params={"date_from": "2026-10-01", "date_to": "2026-10-26"}).json()["months"]
    assert (months[0]["spend_paise"], months[0]["spend_count"]) == (1000, 1)
