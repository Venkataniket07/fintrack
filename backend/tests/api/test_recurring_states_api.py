"""GET /api/recurring tells, for each expected payment since the last one, whether it is paid, due, missed, upcoming or
has no statement; `missed` still counts every payment that did not come. All data is invented."""

import sqlite3
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.services import recurring as service
from tests.api.test_recurring_api import confirmed, one, ok, pay, suggested
from tests.repo.conftest import add_account, add_import, add_party, add_txn

TODAY = date(2026, 4, 20)  # the series below are due on the 5th and last paid on 5 March


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "today", lambda: TODAY)


def cover(db: sqlite3.Connection, account: int, first: str, last: str) -> None:
    imp = add_import(db, account)
    db.execute('UPDATE "import" SET period_from = ?, period_to = ? WHERE id = ?', (first, last, imp))


def expected(client: TestClient, sid: int) -> list[tuple[str, str]]:
    return [(e["date"], e["state"]) for e in one(client, sid)["expected"]]


def test_a_payment_a_statement_covers_and_is_not_there_is_missed(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    cover(db, acc, "2026-01-01", "2026-04-30")
    sid = confirmed(client, db, acc, add_party(db, "Test Loan Company"))
    assert expected(client, sid) == [("2026-03-05", "paid"), ("2026-04-05", "missed"), ("2026-05-05", "upcoming")]
    assert one(client, sid)["missed"] == 1


def test_a_payment_where_no_statement_reaches_is_no_statement_and_missed_still_counts_it(
        client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    cover(db, acc, "2026-01-01", "2026-03-31")
    sid = confirmed(client, db, acc, add_party(db, "Test Loan Company"))
    assert expected(client, sid) == [("2026-03-05", "paid"), ("2026-04-05", "no_statement"), ("2026-05-05", "upcoming")]
    assert one(client, sid)["missed"] == 1


def test_an_account_with_no_statement_at_all_has_nothing_called_missed(client: TestClient, db: sqlite3.Connection) -> None:
    sid = confirmed(client, db, add_account(db), add_party(db, "Test Loan Company"))
    assert [s for _, s in expected(client, sid)] == ["paid", "no_statement", "upcoming"]


def test_each_series_is_judged_by_its_own_accounts_statements(client: TestClient, db: sqlite3.Connection) -> None:
    a, b = add_account(db), add_account(db, name="Test Current Two")
    cover(db, a, "2026-01-01", "2026-04-30")
    cover(db, b, "2026-01-01", "2026-03-31")
    one_a = confirmed(client, db, a, add_party(db, "Test Loan One"))
    one_b = confirmed(client, db, b, add_party(db, "Test Loan Two"))
    assert expected(client, one_a)[1][1] == "missed" and expected(client, one_b)[1][1] == "no_statement"


def test_a_payment_still_in_its_grace_days_is_due(client: TestClient, db: sqlite3.Connection,
                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    acc = add_account(db)
    sid = confirmed(client, db, acc, add_party(db, "Test Loan Company"))
    monkeypatch.setattr(service, "today", lambda: date(2026, 4, 7))
    assert expected(client, sid) == [("2026-03-05", "paid"), ("2026-04-05", "due")]
    monkeypatch.setattr(service, "today", lambda: date(2026, 4, 1))
    assert expected(client, sid) == [("2026-03-05", "paid"), ("2026-04-05", "upcoming")]


def test_a_suggestion_has_its_states_too(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    cover(db, acc, "2026-01-01", "2026-04-30")
    sid = suggested(db, acc, add_party(db, "Test Loan Company"))
    assert expected(client, sid)[1] == ("2026-04-05", "missed")


def test_a_payment_at_a_new_amount_counts_as_paid_for_that_month(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    cover(db, acc, "2026-01-01", "2026-04-30")
    party = add_party(db, "Test Loan Company")
    sid = confirmed(client, db, acc, party)
    other = add_txn(db, acc, "debit", 1_600_000, "2026-04-05", narration="NACH-TEST LOAN 2026-04-05")
    db.execute('UPDATE "transaction" SET party_id = ? WHERE id = ?', (party, other))
    assert expected(client, sid) == [("2026-04-05", "paid"), ("2026-05-05", "upcoming")]


def test_a_dismissed_series_and_one_with_no_rows_have_none(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    sid = confirmed(client, db, acc, add_party(db, "Test Loan Company"))
    ok(client.post(f"/api/recurring/{sid}/dismiss"))
    assert one(client, sid)["expected"] == []
    empty = confirmed(client, db, acc, add_party(db, "Test Loan Two"), amount=900_000)
    db.execute("DELETE FROM recurring_series_txn WHERE series_id = ?", (empty,))
    assert one(client, empty)["expected"] == []


def test_deciding_a_series_answers_with_its_states(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    sid = suggested(db, acc, add_party(db, "Test Loan Company"))
    got = ok(client.post(f"/api/recurring/{sid}/confirm"))
    assert [e["state"] for e in got["expected"]] == ["paid", "no_statement", "upcoming"]


def test_the_states_are_listed_with_no_other_series_changed(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    pay(db, acc, add_party(db, "Test Loan Company"))
    pay(db, acc, add_party(db, "Test Loan Two"), amount=700_000)
    service.run_detector(db)
    items = ok(client.get("/api/recurring"))["items"]
    assert len(items) == 2 and all(i["expected"][0]["state"] == "paid" for i in items)
