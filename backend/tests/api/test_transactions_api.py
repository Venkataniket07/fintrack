"""GET /api/transactions and PATCH /api/transactions/{id}. All data is invented."""

import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import categorize
from tests.repo.conftest import add_account, add_party, add_link, add_txn

CATS = """
refund_category: refund
categories:
  - {key: food, label: Food & Dining, kind: expense, keywords: [swiggy]}
  - {key: refund, label: Refund, kind: income, keywords: [refund]}
  - {key: shopping, label: Shopping, kind: expense, keywords: [amazon]}
"""
SWIGGY = "UPI-SWIGGY-SWIGGY@YBL-YESB0YBLUPI-428157026989-ORDER"


@pytest.fixture(autouse=True)
def cats(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A tmp categories.yaml; the categories in force are reset per test."""
    path = tmp_path / "categories.yaml"
    path.write_text(CATS, encoding="utf-8")
    monkeypatch.setattr(categorize, "CATEGORIES_FILE", path)
    monkeypatch.setattr(categorize, "_active", None)
    return path


def put(conn: sqlite3.Connection, acc: int, date: str = "2026-01-05", direction: str = "debit", amount: int = 10000,
        narration: str = "UPI-TEST MERCHANT ONE", flags: str | None = None, category: str | None = None,
        source: str = "none") -> int:
    """A stored row with the columns the list filters on."""
    tid = add_txn(conn, acc, direction, amount, date, 90000, narration=narration)
    conn.execute('UPDATE "transaction" SET flags = ?, category_key = ?, category_source = ? WHERE id = ?',
                 (flags, category, source, tid))
    return tid


def ids(r: Any) -> list[int]:
    assert r.status_code == 200, r.text
    return [t["id"] for t in r.json()["items"]]


def error(r: Any) -> dict[str, str]:
    assert isinstance(r.json()["detail"], dict), r.text
    return r.json()["detail"]


def test_needs_a_session(anon: TestClient) -> None:
    assert anon.get("/api/transactions").status_code == 401


def test_an_empty_database_lists_nothing(client: TestClient) -> None:
    r = client.get("/api/transactions")
    assert r.status_code == 200
    assert r.json() == {"items": [], "total": 0, "amount_paise": 0, "limit": 100, "offset": 0}


def test_a_page_says_how_much_money_every_matching_row_comes_to_not_only_its_own(client: TestClient,
                                                                                 db: sqlite3.Connection) -> None:
    acc = add_account(db)
    put(db, acc, "2026-01-05", "debit", 100, SWIGGY, category="food", source="rule")
    put(db, acc, "2026-01-06", "credit", 200, "NEFT-TEST EMPLOYER ONE")
    put(db, acc, "2026-01-07", "debit", 400, SWIGGY, category="food", source="rule")
    body = client.get("/api/transactions", params={"limit": 1}).json()
    assert (len(body["items"]), body["total"], body["amount_paise"]) == (1, 3, 700)
    assert client.get("/api/transactions", params={"category": "food"}).json()["amount_paise"] == 500


def test_a_row_says_who_set_its_person(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    by_hand, by_link, nobody, untouched = (put(db, acc, f"2026-01-0{i}", "debit", 100 + i, "UPI-TEST SHOP") for i in range(1, 5))
    person = add_party(db, "Test Person", "person")
    for t, source, who in ((by_hand, "manual", person), (by_link, "link", person), (nobody, "manual", None)):
        db.execute('UPDATE "transaction" SET person_id = ?, person_source = ? WHERE id = ?', (who, source, t))
    got = {t["id"]: t["person_source"] for t in client.get("/api/transactions").json()["items"]}
    assert got == {by_hand: "manual", by_link: "link", nobody: "manual", untouched: None}


def test_rows_come_newest_first_with_their_fields(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    first = put(db, acc, "2026-01-05", "debit", 12345, SWIGGY, flags="balance-break,long-narration",
                category="food", source="rule")
    same_day = put(db, acc, "2026-01-05", "credit", 500, "NEFT-TEST EMPLOYER ONE")
    last = put(db, acc, "2026-01-09", "debit", 700, "ATM WDL TEST BRANCH 000321")

    r = client.get("/api/transactions")
    assert ids(r) == [last, same_day, first]  # same day: the later row first
    row = r.json()["items"][2]
    assert row == {
        "id": first, "account_id": acc, "txn_date": "2026-01-05", "direction": "debit", "amount_paise": 12345,
        "balance_paise": 90000, "narration": SWIGGY, "ref_no": None, "channel": None,
        "flags": ["balance-break", "long-narration"], "category_key": "food", "category_source": "rule",
        "transfer_link_id": None, "transfer_status": None, "transfer_score": None, "person_suggested": False,
        "note": None, "payee_id": None, "payee_name": None, "person_id": None, "person_name": None,
        "person_source": None, "description": "Swiggy",
    }
    assert r.json()["items"][1]["flags"] == []


def test_filters_by_account(client: TestClient, db: sqlite3.Connection) -> None:
    a, b = add_account(db, name="Test Savings"), add_account(db, name="Test Current")
    one, two = put(db, a), put(db, b, narration="UPI-TEST SHOP TWO")
    assert ids(client.get("/api/transactions", params={"account_id": a})) == [one]
    assert ids(client.get("/api/transactions", params={"account_id": b})) == [two]
    assert ids(client.get("/api/transactions", params={"account_id": 99})) == []


def test_filters_by_date_range_both_ends_included(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    d4, d5, d6, d7 = (put(db, acc, f"2026-01-0{d}", narration=f"UPI-TEST ROW {d}") for d in (4, 5, 6, 7))
    get = lambda **p: ids(client.get("/api/transactions", params=p))  # noqa: E731
    assert get(date_from="2026-01-05", date_to="2026-01-06") == [d6, d5]
    assert get(date_from="2026-01-06") == [d7, d6]
    assert get(date_to="2026-01-04") == [d4]


def test_a_backwards_range_is_refused(client: TestClient) -> None:
    r = client.get("/api/transactions", params={"date_from": "2026-02-01", "date_to": "2026-01-01"})
    assert r.status_code == 400
    assert error(r)["code"] == "bad_range"


def test_a_bad_date_is_refused(client: TestClient) -> None:
    assert client.get("/api/transactions", params={"date_from": "05/01/2026"}).status_code == 422


def test_filters_by_category_and_uncategorised(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    food = put(db, acc, "2026-01-05", category="food", source="rule")
    manual = put(db, acc, "2026-01-06", category="food", source="manual")
    shop = put(db, acc, "2026-01-07", category="shopping", source="rule")
    none = put(db, acc, "2026-01-08")
    get = lambda **p: ids(client.get("/api/transactions", params=p))  # noqa: E731
    assert get(category="food") == [manual, food]
    assert get(category="shopping") == [shop]
    assert get(uncategorised="true") == [none]
    assert get(uncategorised="false") == [shop, manual, food]  # like flagged: false means the other side


def test_asking_for_a_category_and_uncategorised_together_is_refused(client: TestClient) -> None:
    r = client.get("/api/transactions", params={"category": "food", "uncategorised": "true"})
    assert r.status_code == 400
    assert error(r)["code"] == "conflicting_filters"


def test_filters_by_flagged(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    clean = put(db, acc, "2026-01-05")
    flagged = put(db, acc, "2026-01-06", flags="header-text")
    get = lambda **p: ids(client.get("/api/transactions", params=p))  # noqa: E731
    assert get(flagged="true") == [flagged]
    assert get(flagged="false") == [clean]
    assert get() == [flagged, clean]


def test_filters_combine(client: TestClient, db: sqlite3.Connection) -> None:
    a, b = add_account(db, name="Test Savings"), add_account(db, name="Test Current")
    hit = put(db, a, "2026-01-06", flags="balance-break")
    put(db, a, "2026-01-06", amount=200)  # not flagged
    put(db, b, "2026-01-06", flags="balance-break")  # other account
    put(db, a, "2026-02-06", flags="balance-break")  # other month
    r = client.get("/api/transactions", params={"account_id": a, "date_from": "2026-01-01", "date_to": "2026-01-31",
                                                "flagged": "true", "uncategorised": "true"})
    assert ids(r) == [hit]
    assert r.json()["total"] == 1


def test_paging_keeps_the_total_of_the_filtered_set(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    rows = [put(db, acc, f"2026-01-{d:02d}", narration=f"UPI-TEST ROW {d}") for d in range(1, 8)]
    newest_first = rows[::-1]
    r = client.get("/api/transactions", params={"limit": 3})
    assert ids(r) == newest_first[:3]
    assert (r.json()["total"], r.json()["limit"], r.json()["offset"]) == (7, 3, 0)
    assert ids(client.get("/api/transactions", params={"limit": 3, "offset": 3})) == newest_first[3:6]
    last = client.get("/api/transactions", params={"limit": 3, "offset": 6})
    assert ids(last) == newest_first[6:]
    beyond = client.get("/api/transactions", params={"limit": 3, "offset": 30})
    assert ids(beyond) == [] and beyond.json()["total"] == 7


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 501}, {"offset": -1}])
def test_paging_limits_are_enforced(client: TestClient, params: dict[str, int]) -> None:
    assert client.get("/api/transactions", params=params).status_code == 422


def test_patch_sets_the_category_by_hand(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    t = put(db, acc, narration=SWIGGY, category="food", source="rule")
    r = client.patch(f"/api/transactions/{t}", json={"category_key": "shopping"})
    assert r.status_code == 200
    assert (r.json()["id"], r.json()["category_key"], r.json()["category_source"]) == (t, "shopping", "manual")
    assert db.execute('SELECT category_key, category_source FROM "transaction" WHERE id = ?',
                      (t,)).fetchone() == ("shopping", "manual")


def test_patch_can_change_a_manual_choice(client: TestClient, db: sqlite3.Connection) -> None:
    t = put(db, add_account(db), category="food", source="manual")
    r = client.patch(f"/api/transactions/{t}", json={"category_key": "refund"})
    assert (r.json()["category_key"], r.json()["category_source"]) == ("refund", "manual")


def test_patch_touches_only_that_row(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    t, other = put(db, acc, narration=SWIGGY), put(db, acc, "2026-01-06", narration=SWIGGY)
    client.patch(f"/api/transactions/{t}", json={"category_key": "shopping"})
    assert db.execute('SELECT category_source FROM "transaction" WHERE id = ?', (other,)).fetchone()[0] == "none"


def test_patch_an_unknown_row_is_404(client: TestClient) -> None:
    r = client.patch("/api/transactions/999", json={"category_key": "food"})
    assert r.status_code == 404
    assert error(r)["code"] == "transaction_not_found"


def test_patch_an_unknown_category_is_refused_and_changes_nothing(client: TestClient, db: sqlite3.Connection) -> None:
    t = put(db, add_account(db), category="food", source="rule")
    r = client.patch(f"/api/transactions/{t}", json={"category_key": "groceries"})
    assert r.status_code == 400
    assert error(r)["code"] == "unknown_category"
    assert db.execute('SELECT category_key, category_source FROM "transaction" WHERE id = ?',
                      (t,)).fetchone() == ("food", "rule")


@pytest.mark.parametrize("body", [{}, {"category_key": None}, {"category_key": "food", "amount_paise": 1}])
def test_patch_takes_exactly_a_category_key(client: TestClient, db: sqlite3.Connection, body: dict[str, Any]) -> None:
    t = put(db, add_account(db))
    assert client.patch(f"/api/transactions/{t}", json=body).status_code == 422


def test_a_manual_edit_survives_a_category_reload(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    t = put(db, acc, narration=SWIGGY)  # the rules would say food
    client.post("/api/categories/reload")
    assert db.execute('SELECT category_key, category_source FROM "transaction" WHERE id = ?',
                      (t,)).fetchone() == ("food", "rule")

    assert client.patch(f"/api/transactions/{t}", json={"category_key": "refund"}).status_code == 200
    r = client.post("/api/categories/reload")
    assert r.json()["manual"] == 1
    assert db.execute('SELECT category_key, category_source FROM "transaction" WHERE id = ?',
                      (t,)).fetchone() == ("refund", "manual")
    assert client.get("/api/transactions").json()["items"][0]["category_source"] == "manual"


def linked(db: sqlite3.Connection, status: str, amount: int = 5000, date: str = "2026-01-05") -> tuple[int, int, int]:
    """(debit row, credit row, link) in two new accounts."""
    a, b = add_account(db, name="Test Savings"), add_account(db, "current", "Test Current")
    d = put(db, a, date, "debit", amount, narration="UPI-TEST OUT")
    c = put(db, b, date, "credit", amount, narration="UPI-TEST IN")
    return d, c, add_link(db, a, b, amount, d, c, status)


def test_filters_by_transfer_status(client: TestClient, db: sqlite3.Connection) -> None:
    free = put(db, add_account(db, name="Test Other"), "2026-01-01", narration="UPI-TEST FREE")
    sd, sc, _ = linked(db, "suggested", 100, "2026-01-02")
    cd, cc, _ = linked(db, "confirmed", 200, "2026-01-03")
    rd, rc, _ = linked(db, "rejected", 300, "2026-01-04")  # a rejected link holds nothing
    get = lambda **p: ids(client.get("/api/transactions", params=p))  # noqa: E731
    assert get(transfer="confirmed") == [cc, cd]
    assert get(transfer="suggested") == [sc, sd]
    assert get(transfer="any") == [cc, cd, sc, sd]
    assert get(transfer="none") == [rc, rd, free]
    assert get() == [rc, rd, cc, cd, sc, sd, free]  # no filter: every row


def test_the_transfer_filter_keeps_the_total_and_combines_with_other_filters(client: TestClient,
                                                                            db: sqlite3.Connection) -> None:
    d1, _, _ = linked(db, "confirmed", 100, "2026-01-02")
    _, c2, _ = linked(db, "confirmed", 200, "2026-02-02")
    put(db, add_account(db, name="Test Other"), "2026-02-03", narration="UPI-TEST FREE")  # in no transfer
    r = client.get("/api/transactions", params={"transfer": "confirmed", "date_from": "2026-02-01", "limit": 1})
    assert ids(r) == [c2] and r.json()["total"] == 2  # both legs of the February link, one on this page
    assert ids(client.get("/api/transactions", params={"transfer": "confirmed", "limit": 1, "offset": 3})) == [d1]


def test_an_unknown_transfer_filter_is_refused(client: TestClient) -> None:
    assert client.get("/api/transactions", params={"transfer": "maybe"}).status_code == 422


def cands(client: TestClient, txn: int) -> Any:
    r = client.get(f"/api/transactions/{txn}/link-candidates")
    assert r.status_code == 200, r.text
    return r.json()


def test_link_candidates_are_the_opposite_free_rows_of_the_same_amount_in_other_accounts(
        client: TestClient, db: sqlite3.Connection) -> None:
    a, b, c = add_account(db, name="Test A"), add_account(db, "current", "Test B"), add_account(db, name="Test C")
    row = put(db, a, "2026-01-10", "debit", 5000, narration="UPI-TEST OUT")
    near = put(db, b, "2026-01-11", "credit", 5000, narration="UPI-TEST IN ONE")
    far = put(db, c, "2026-03-01", "credit", 5000, narration="UPI-TEST IN TWO")
    put(db, b, "2026-01-10", "credit", 5001, narration="UPI-TEST OTHER AMOUNT")
    put(db, b, "2026-01-10", "debit", 5000, narration="UPI-TEST SAME SIDE")
    put(db, a, "2026-01-10", "credit", 5000, narration="UPI-TEST SAME ACCOUNT")
    taken = put(db, b, "2026-01-10", "credit", 5000, narration="UPI-TEST TAKEN")
    other = put(db, a, "2026-01-10", "debit", 5000, narration="UPI-TEST OTHER OUT")
    add_link(db, a, b, 5000, other, taken, "suggested")  # a live link holds its rows
    out = cands(client, row)
    assert [t["id"] for t in out["items"]] == [near, far]  # nearest date first
    assert out["count"] == 2
    assert out["items"][0]["transfer_status"] is None


def test_link_candidates_ignore_the_three_day_window_and_a_rejected_link(client: TestClient,
                                                                       db: sqlite3.Connection) -> None:
    d, c, _ = linked(db, "rejected", 7000, "2026-01-05")
    assert [t["id"] for t in cands(client, d)["items"]] == [c]


def test_link_candidates_are_capped_but_count_them_all(client: TestClient, db: sqlite3.Connection) -> None:
    a, b = add_account(db, name="Test A"), add_account(db, "current", "Test B")
    row = put(db, a, "2026-01-10", "debit", 5000)
    for n in range(60):
        put(db, b, "2026-01-10", "credit", 5000, narration=f"UPI-TEST IN {n}")
    out = cands(client, row)
    assert out["count"] == 60 and len(out["items"]) == 50


def test_link_candidates_of_an_unknown_row_are_404(client: TestClient) -> None:
    r = client.get("/api/transactions/999/link-candidates")
    assert r.status_code == 404
    assert error(r)["code"] == "transaction_not_found"
