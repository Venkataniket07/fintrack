"""GET /api/recurring and the confirm and dismiss actions: series states, due dates, missed payments,
drift, and new rows joining a confirmed series. All data is invented."""

import importlib
import sqlite3
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.services import imports
from app.services import recurring as service
from tests.repo.conftest import NOW, add_account, add_link, add_party, add_txn, count, insert

TODAY = date(2026, 4, 20)
DAYS = ("2026-01-05", "2026-02-05", "2026-03-05")


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "today", lambda: TODAY)


def ok(r: Any, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def refused(r: Any, status: int, code: str) -> None:
    assert r.status_code == status, r.text
    assert r.json()["detail"]["code"] == code, r.text


def pay(db: sqlite3.Connection, account: int, party: int, days: tuple[str, ...] = DAYS, amount: int = 1_500_000,
        direction: str = "debit") -> list[int]:
    """Rows of one payment, each with the party set."""
    ids = [add_txn(db, account, direction, amount, d, narration=f"NACH-TEST LOAN {d}") for d in days]
    db.executemany('UPDATE "transaction" SET party_id = ? WHERE id = ?', [(party, i) for i in ids])
    return ids


def suggested(db: sqlite3.Connection, account: int, party: int, days: tuple[str, ...] = DAYS,
              amount: int = 1_500_000) -> int:
    """Rows, then the detector's one suggestion for them."""
    pay(db, account, party, days, amount)
    service.run_detector(db)
    (sid,) = (r[0] for r in db.execute(
        "SELECT id FROM recurring_series WHERE expected_amount_paise = ? AND party_id = ?", (amount, party)))
    return sid


def confirmed(client: TestClient, db: sqlite3.Connection, account: int, party: int, days: tuple[str, ...] = DAYS,
              amount: int = 1_500_000) -> int:
    sid = suggested(db, account, party, days, amount)
    ok(client.post(f"/api/recurring/{sid}/confirm"))
    return sid


def one(client: TestClient, sid: int) -> dict[str, Any]:
    return next(s for s in ok(client.get("/api/recurring"))["items"] if s["id"] == sid)


def occurrences(db: sqlite3.Connection, sid: int) -> list[int]:
    return [r[0] for r in db.execute(
        "SELECT transaction_id FROM recurring_series_txn WHERE series_id = ? ORDER BY transaction_id", (sid,))]


def status_of(db: sqlite3.Connection, sid: int) -> tuple[str, str | None]:
    return db.execute("SELECT status, decided_at FROM recurring_series WHERE id = ?", (sid,)).fetchone()


def test_needs_a_session(anon: TestClient) -> None:
    assert anon.get("/api/recurring").status_code == 401
    assert anon.post("/api/recurring/1/confirm").status_code == 401
    assert anon.post("/api/recurring/1/dismiss").status_code == 401


def test_a_series_has_a_score_and_the_reasons_it_adds_up_from(client: TestClient, db: sqlite3.Connection) -> None:
    sid = suggested(db, add_account(db), add_party(db, "Test Loan Company"))
    got = one(client, sid)
    assert got["score"] == 79
    assert got["reasons"] == [
        {"points": 9, "text": "3 payments seen"},
        {"points": 25, "text": "Paid every month it could be seen"},
        {"points": 25, "text": "Exactly the same amount every time"},
        {"points": 20, "text": "On or just after the 5th every time"},
        {"points": 0, "text": "Only 3 payments so far"},
    ]
    assert got["score"] == sum(r["points"] for r in got["reasons"])


def test_a_series_of_rows_in_an_investment_category_says_so(client: TestClient, db: sqlite3.Connection) -> None:
    acct = add_account(db)
    sip = suggested(db, acct, add_party(db, "Test Fund One"), amount=500_000)
    for i in occurrences(db, sip):
        db.execute('UPDATE "transaction" SET category_key = ?, category_source = ? WHERE id = ?', ("investments", "rule", i))
    rent = suggested(db, acct, add_party(db, "Test Landlord"), amount=900_000)
    for i in occurrences(db, rent):
        db.execute('UPDATE "transaction" SET category_key = ?, category_source = ? WHERE id = ?', ("groceries", "rule", i))
    plain = suggested(db, acct, add_party(db, "Test Loan Company"))
    got = {s["id"]: s["invest"] for s in ok(client.get("/api/recurring"))["items"]}
    assert got == {sip: True, rent: False, plain: False}


def test_a_series_is_an_investment_only_when_most_of_its_rows_are(client: TestClient, db: sqlite3.Connection) -> None:
    sid = suggested(db, add_account(db), add_party(db, "Test Fund One"), amount=500_000)
    first, second, *_ = occurrences(db, sid)
    db.execute('UPDATE "transaction" SET category_key = ?, category_source = ? WHERE id = ?', ("investments", "rule", first))
    assert one(client, sid)["invest"] is False
    db.execute('UPDATE "transaction" SET category_key = ?, category_source = ? WHERE id = ?', ("investments", "rule", second))
    assert one(client, sid)["invest"] is True


def test_a_dismissed_series_has_no_score_to_show(client: TestClient, db: sqlite3.Connection) -> None:
    sid = suggested(db, add_account(db), add_party(db, "Test Loan Company"))
    ok(client.post(f"/api/recurring/{sid}/dismiss"))
    got = one(client, sid)
    assert got["score"] is None and got["reasons"] == []


def test_confirming_a_suggestion_sets_the_status_and_the_time(client: TestClient, db: sqlite3.Connection) -> None:
    sid = suggested(db, add_account(db), add_party(db, "Test Loan Company"))
    assert status_of(db, sid) == ("suggested", None)
    assert ok(client.post(f"/api/recurring/{sid}/confirm"))["status"] == "confirmed"
    status, decided = status_of(db, sid)
    assert status == "confirmed" and decided is not None


def test_dismissing_a_suggestion_keeps_it_and_its_rows(client: TestClient, db: sqlite3.Connection) -> None:
    sid = suggested(db, add_account(db), add_party(db, "Test Loan Company"))
    rows = occurrences(db, sid)
    assert ok(client.post(f"/api/recurring/{sid}/dismiss"))["status"] == "dismissed"
    status, decided = status_of(db, sid)
    assert status == "dismissed" and decided is not None and occurrences(db, sid) == rows


def test_a_dismissed_series_is_not_suggested_again(client: TestClient, db: sqlite3.Connection) -> None:
    acct, loan = add_account(db), add_party(db, "Test Loan Company")
    sid = suggested(db, acct, loan)
    ok(client.post(f"/api/recurring/{sid}/dismiss"))
    pay(db, acct, loan, ("2026-04-05",))
    service.run_detector(db)
    assert [r[0] for r in db.execute("SELECT status FROM recurring_series")] == ["dismissed"]


def test_confirming_again_changes_nothing(client: TestClient, db: sqlite3.Connection) -> None:
    sid = confirmed(client, db, add_account(db), add_party(db, "Test Loan Company"))
    first = status_of(db, sid)
    assert ok(client.post(f"/api/recurring/{sid}/confirm"))["status"] == "confirmed"
    assert status_of(db, sid) == first


def test_a_confirmed_series_can_be_dismissed_and_keeps_its_rows(client: TestClient, db: sqlite3.Connection) -> None:
    acct, loan = add_account(db), add_party(db, "Test Loan Company")
    sid = confirmed(client, db, acct, loan)
    rows = occurrences(db, sid)
    ok(client.post(f"/api/recurring/{sid}/dismiss"))
    service.run_detector(db)
    assert status_of(db, sid)[0] == "dismissed" and occurrences(db, sid) == rows and count(db, "recurring_series") == 1


def test_a_dismissed_series_can_be_confirmed_after_all(client: TestClient, db: sqlite3.Connection) -> None:
    sid = suggested(db, add_account(db), add_party(db, "Test Loan Company"))
    ok(client.post(f"/api/recurring/{sid}/dismiss"))
    assert ok(client.post(f"/api/recurring/{sid}/confirm"))["status"] == "confirmed"


def test_a_decision_touches_only_that_series(client: TestClient, db: sqlite3.Connection) -> None:
    acct = add_account(db)
    a = suggested(db, acct, add_party(db, "Test Loan Company"))
    b = suggested(db, acct, add_party(db, "Test Gym"), amount=70_000)
    ok(client.post(f"/api/recurring/{a}/confirm"))
    assert status_of(db, b) == ("suggested", None)


def test_an_unknown_series_is_a_404(client: TestClient) -> None:
    refused(client.post("/api/recurring/999/confirm"), 404, "unknown_series")
    refused(client.post("/api/recurring/999/dismiss"), 404, "unknown_series")


def test_a_series_is_listed_with_its_names_rows_and_dates(client: TestClient, db: sqlite3.Connection) -> None:
    acct = add_account(db, name="Test Savings One")
    loan = add_party(db, "Test Loan Company")
    sid = suggested(db, acct, loan)
    assert one(client, sid) == {
        "id": sid, "account_id": acct, "account_name": "Test Savings One", "party_id": loan,
        "party_name": "Test Loan Company", "direction": "debit", "cadence": "monthly", "due_day": 5,
        "expected_amount_paise": 1_500_000, "status": "suggested", "occurrences": 3, "first_date": "2026-01-05",
        "last_date": "2026-03-05", "next_due": "2026-05-05", "missed": 1, "drift_paise": None, "drift_date": None,
        "invest": False,
        "expected": [{"date": "2026-03-05", "state": "paid"}, {"date": "2026-04-05", "state": "no_statement"},
                     {"date": "2026-05-05", "state": "upcoming"}],
        "score": 79, "reasons": [
            {"points": 9, "text": "3 payments seen"}, {"points": 25, "text": "Paid every month it could be seen"},
            {"points": 25, "text": "Exactly the same amount every time"},
            {"points": 20, "text": "On or just after the 5th every time"}, {"points": 0, "text": "Only 3 payments so far"}]}


def test_the_list_filters_by_status_and_puts_suggestions_first(client: TestClient, db: sqlite3.Connection) -> None:
    acct = add_account(db)
    conf = confirmed(client, db, acct, add_party(db, "Test Loan Company"))
    sug = suggested(db, acct, add_party(db, "Test Gym"), amount=70_000)
    dis = suggested(db, acct, add_party(db, "Test Club"), amount=30_000)
    ok(client.post(f"/api/recurring/{dis}/dismiss"))
    assert [s["id"] for s in ok(client.get("/api/recurring"))["items"]] == [sug, conf, dis]
    assert [s["id"] for s in ok(client.get("/api/recurring?status=confirmed"))["items"]] == [conf]
    assert client.get("/api/recurring?status=other").status_code == 422


def test_an_empty_list(client: TestClient) -> None:
    assert ok(client.get("/api/recurring")) == {"items": [], "total": 0}


def test_a_payment_not_yet_due_is_not_missed(client: TestClient, db: sqlite3.Connection,
                                             monkeypatch: pytest.MonkeyPatch) -> None:
    sid = confirmed(client, db, add_account(db), add_party(db, "Test Loan Company"))
    monkeypatch.setattr(service, "today", lambda: date(2026, 3, 20))
    s = one(client, sid)
    assert (s["next_due"], s["missed"]) == ("2026-04-05", 0)


def test_a_missed_month_is_counted_and_the_next_due_moves_on(client: TestClient, db: sqlite3.Connection) -> None:
    # last paid on 5 March; today is 20 April, past 5 April plus the grace
    sid = confirmed(client, db, add_account(db), add_party(db, "Test Loan Company"))
    s = one(client, sid)
    assert (s["next_due"], s["missed"]) == ("2026-05-05", 1)


def test_paying_in_the_grace_is_not_missed(client: TestClient, db: sqlite3.Connection,
                                           monkeypatch: pytest.MonkeyPatch) -> None:
    sid = confirmed(client, db, add_account(db), add_party(db, "Test Loan Company"))
    monkeypatch.setattr(service, "today", lambda: date(2026, 4, 9))
    s = one(client, sid)
    assert (s["next_due"], s["missed"]) == ("2026-04-05", 0)


def test_rent_whose_day_varies_is_missed_only_after_the_month_ends(client: TestClient, db: sqlite3.Connection,
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    sid = confirmed(client, db, add_account(db), add_party(db, "Test Landlord"),
                    ("2026-01-02", "2026-02-07", "2026-03-04"), 5_000_000)
    s = one(client, sid)
    assert (s["due_day"], s["next_due"], s["missed"]) == (None, "2026-04-04", 0)
    monkeypatch.setattr(service, "today", lambda: date(2026, 5, 6))
    s = one(client, sid)
    assert (s["next_due"], s["missed"]) == ("2026-05-04", 1)


def test_a_suggestion_has_a_next_due_too(client: TestClient, db: sqlite3.Connection) -> None:
    sid = suggested(db, add_account(db), add_party(db, "Test Loan Company"))
    assert one(client, sid)["next_due"] == "2026-05-05"


def test_a_dismissed_series_has_no_due_date_and_no_missed(client: TestClient, db: sqlite3.Connection) -> None:
    sid = suggested(db, add_account(db), add_party(db, "Test Loan Company"))
    ok(client.post(f"/api/recurring/{sid}/dismiss"))
    s = one(client, sid)
    assert (s["next_due"], s["missed"], s["drift_paise"]) == (None, 0, None)


def test_a_series_that_lost_all_its_rows_stays_confirmed_with_no_dates(client: TestClient,
                                                                       db: sqlite3.Connection) -> None:
    acct, loan = add_account(db), add_party(db, "Test Loan Company")
    sid = confirmed(client, db, acct, loan)
    db.execute('DELETE FROM "transaction"')  # an undo took the rows
    service.run_detector(db)
    s = one(client, sid)
    assert s["status"] == "confirmed" and s["occurrences"] == 0
    assert (s["first_date"], s["last_date"], s["next_due"], s["missed"]) == (None, None, None, 0)


def test_a_new_amount_after_the_last_payment_shows_as_drift(client: TestClient, db: sqlite3.Connection) -> None:
    acct, landlord = add_account(db), add_party(db, "Test Landlord")
    sid = confirmed(client, db, acct, landlord, ("2026-01-03", "2026-02-03", "2026-03-03"), 5_000_000)
    pay(db, acct, landlord, ("2026-04-02",), 5_500_000)
    s = one(client, sid)
    assert (s["drift_paise"], s["drift_date"]) == (500_000, "2026-04-02")
    assert (s["next_due"], s["missed"]) == ("2026-05-03", 0)  # the April payment was made, at the new amount


def test_a_lower_amount_is_negative_drift(client: TestClient, db: sqlite3.Connection) -> None:
    acct, landlord = add_account(db), add_party(db, "Test Landlord")
    sid = confirmed(client, db, acct, landlord, ("2026-01-03", "2026-02-03", "2026-03-03"), 5_000_000)
    pay(db, acct, landlord, ("2026-04-02",), 4_900_000)
    assert one(client, sid)["drift_paise"] == -100_000


def test_the_latest_other_amount_is_the_drift(client: TestClient, db: sqlite3.Connection) -> None:
    acct, landlord = add_account(db), add_party(db, "Test Landlord")
    sid = confirmed(client, db, acct, landlord, ("2026-01-03", "2026-02-03", "2026-03-03"), 5_000_000)
    pay(db, acct, landlord, ("2026-03-20",), 5_200_000)
    pay(db, acct, landlord, ("2026-04-03",), 5_400_000)
    assert one(client, sid)["drift_paise"] == 400_000


def test_an_other_amount_before_the_last_payment_is_not_drift(client: TestClient, db: sqlite3.Connection) -> None:
    acct, landlord = add_account(db), add_party(db, "Test Landlord")
    pay(db, acct, landlord, ("2025-12-20",), 123_400)
    sid = confirmed(client, db, acct, landlord, ("2026-01-03", "2026-02-03", "2026-03-03"), 5_000_000)
    assert one(client, sid)["drift_paise"] is None


def test_a_row_of_another_confirmed_series_is_not_drift(client: TestClient, db: sqlite3.Connection) -> None:
    acct, landlord = add_account(db), add_party(db, "Test Landlord")
    rent = confirmed(client, db, acct, landlord, ("2026-01-03", "2026-02-03", "2026-03-03"), 5_000_000)
    confirmed(client, db, acct, landlord, ("2026-02-10", "2026-03-10", "2026-04-10"), 200_000)  # a second payment
    assert one(client, rent)["drift_paise"] is None


def test_another_account_or_direction_is_not_drift(client: TestClient, db: sqlite3.Connection) -> None:
    acct, landlord = add_account(db), add_party(db, "Test Landlord")
    other = add_account(db, name="Test Savings Two")
    sid = confirmed(client, db, acct, landlord, ("2026-01-03", "2026-02-03", "2026-03-03"), 5_000_000)
    pay(db, other, landlord, ("2026-04-02",), 5_500_000)
    pay(db, acct, landlord, ("2026-04-02",), 5_500_000, "credit")
    assert one(client, sid)["drift_paise"] is None


def test_a_row_in_a_confirmed_transfer_is_not_drift(client: TestClient, db: sqlite3.Connection) -> None:
    acct, landlord, dep = add_account(db), add_party(db, "Test Landlord"), add_account(db, "deposit", "Test Deposit")
    sid = confirmed(client, db, acct, landlord, ("2026-01-03", "2026-02-03", "2026-03-03"), 5_000_000)
    (moved,) = pay(db, acct, landlord, ("2026-04-02",), 5_500_000)
    add_link(db, acct, dep, 5_500_000, debit_txn=moved, status="confirmed")
    assert one(client, sid)["drift_paise"] is None


def test_a_new_row_of_a_confirmed_series_joins_it(client: TestClient, db: sqlite3.Connection) -> None:
    acct, loan = add_account(db), add_party(db, "Test Loan Company")
    sid = confirmed(client, db, acct, loan)
    (new,) = pay(db, acct, loan, ("2026-04-05",))
    service.run_detector(db)
    assert new in occurrences(db, sid) and len(occurrences(db, sid)) == 4
    s = one(client, sid)
    assert (s["last_date"], s["next_due"], s["missed"]) == ("2026-04-05", "2026-05-05", 0)


def test_one_new_row_is_enough_after_the_rows_were_undone(client: TestClient, db: sqlite3.Connection) -> None:
    acct, loan = add_account(db), add_party(db, "Test Loan Company")
    sid = confirmed(client, db, acct, loan)
    db.execute('DELETE FROM "transaction"')
    (new,) = pay(db, acct, loan, ("2026-03-05",))
    service.run_detector(db)
    assert occurrences(db, sid) == [new] and count(db, "recurring_series") == 1


def test_the_import_hook_attaches_too(client: TestClient, db: sqlite3.Connection) -> None:
    acct, loan = add_account(db), add_party(db, "Test Loan Company")
    sid = confirmed(client, db, acct, loan)
    (new,) = pay(db, acct, loan, ("2026-04-05",))
    service.after_import(db, 1)
    assert new in occurrences(db, sid)


def test_a_dismissed_series_takes_no_new_rows(client: TestClient, db: sqlite3.Connection) -> None:
    acct, loan = add_account(db), add_party(db, "Test Loan Company")
    sid = suggested(db, acct, loan)
    ok(client.post(f"/api/recurring/{sid}/dismiss"))
    pay(db, acct, loan, ("2026-04-05",))
    service.run_detector(db)
    assert len(occurrences(db, sid)) == 3


def test_a_row_of_another_amount_does_not_join(client: TestClient, db: sqlite3.Connection) -> None:
    acct, loan = add_account(db), add_party(db, "Test Loan Company")
    sid = confirmed(client, db, acct, loan)
    pay(db, acct, loan, ("2026-04-05",), 99_900)
    service.run_detector(db)
    assert len(occurrences(db, sid)) == 3


def test_a_row_in_a_confirmed_transfer_does_not_join(client: TestClient, db: sqlite3.Connection) -> None:
    acct, loan, dep = add_account(db), add_party(db, "Test Loan Company"), add_account(db, "deposit", "Test Deposit")
    sid = confirmed(client, db, acct, loan)
    (new,) = pay(db, acct, loan, ("2026-04-05",))
    add_link(db, acct, dep, 1_500_000, debit_txn=new, status="confirmed")
    service.run_detector(db)
    assert len(occurrences(db, sid)) == 3


def test_a_row_is_not_taken_from_another_series(client: TestClient, db: sqlite3.Connection) -> None:
    acct, loan = add_account(db), add_party(db, "Test Loan Company")
    sid = confirmed(client, db, acct, loan)
    other = insert(
        db, "INSERT INTO recurring_series (account_id, party_id, direction, cadence, expected_amount_paise, status,"
        " created_at) VALUES (?, ?, 'debit', 'quarterly', ?, 'suggested', ?)", (acct, loan, 1_500_000, NOW))
    (new,) = pay(db, acct, loan, ("2026-04-05",))
    db.execute("INSERT INTO recurring_series_txn (transaction_id, series_id, account_id, direction)"
               " VALUES (?, ?, ?, 'debit')", (new, other, acct))
    service.run_detector(db)
    assert new not in occurrences(db, sid)


def test_a_row_that_two_confirmed_series_could_take_joins_neither(client: TestClient, db: sqlite3.Connection) -> None:
    acct, loan = add_account(db), add_party(db, "Test Loan Company")
    first = confirmed(client, db, acct, loan)
    second = insert(
        db, "INSERT INTO recurring_series (account_id, party_id, direction, cadence, expected_amount_paise, status,"
        " created_at, decided_at) VALUES (?, ?, 'debit', 'quarterly', ?, 'confirmed', ?, ?)",
        (acct, loan, 1_500_000, NOW, NOW))
    (new,) = pay(db, acct, loan, ("2026-04-05",))
    service.run_detector(db)
    assert new not in occurrences(db, first) and new not in occurrences(db, second)


def test_the_api_makes_the_detector_hooks_live() -> None:
    importlib.import_module("app.main")
    assert service.after_import in imports.POST_IMPORT_HOOKS and service.after_undo in imports.POST_UNDO_HOOKS


def three(client: TestClient, db: sqlite3.Connection) -> tuple[int, int, int]:
    acct = add_account(db)
    conf = confirmed(client, db, acct, add_party(db, "Test Loan Company"))
    sug = suggested(db, acct, add_party(db, "Test Gym"), amount=70_000)
    dis = suggested(db, acct, add_party(db, "Test Club"), amount=30_000)
    ok(client.post(f"/api/recurring/{dis}/dismiss"))
    return sug, conf, dis


def test_a_page_of_the_list_says_how_many_there_are_in_all(client: TestClient, db: sqlite3.Connection) -> None:
    sug, conf, dis = three(client, db)
    first = ok(client.get("/api/recurring?limit=2"))
    assert ([s["id"] for s in first["items"]], first["total"]) == ([sug, conf], 3)
    rest = ok(client.get("/api/recurring?limit=2&offset=2"))
    assert ([s["id"] for s in rest["items"]], rest["total"]) == ([dis], 3)
    assert ok(client.get("/api/recurring?offset=3"))["items"] == []


def test_the_total_follows_the_status_asked_for(client: TestClient, db: sqlite3.Connection) -> None:
    _, conf, _ = three(client, db)
    got = ok(client.get("/api/recurring?status=confirmed&limit=1"))
    assert ([s["id"] for s in got["items"]], got["total"]) == ([conf], 1)


def test_the_series_not_on_the_page_are_never_worked_out(client: TestClient, db: sqlite3.Connection,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    three(client, db)
    worked: list[int] = []
    real = service._view

    def counted(conn: Any, s: Any, *a: Any) -> Any:
        worked.append(s.id)
        return real(conn, s, *a)

    monkeypatch.setattr(service, "_view", counted)
    assert len(ok(client.get("/api/recurring?limit=1"))["items"]) == 1
    assert len(worked) == 1


@pytest.mark.parametrize("query", ["limit=0", "limit=501", "offset=-1", "offset=" + "9" * 25])
def test_the_page_limits_are_bounded(client: TestClient, query: str) -> None:
    assert client.get(f"/api/recurring?{query}").status_code == 422
