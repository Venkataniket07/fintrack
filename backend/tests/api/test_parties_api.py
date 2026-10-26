"""GET /api/parties, PATCH /api/parties/{id}, POST /api/parties/{id}/merge (task 10.2). All data is invented."""

import sqlite3
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import narration
from app.repo import parties
from app.services import counterparties
from tests.repo.conftest import NOW, add_account, add_party, add_txn, count, insert, self_id


def ok(r: Any, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def refused(r: Any, status: int, code: str) -> None:
    assert r.status_code == status, r.text
    assert r.json()["detail"]["code"] == code, r.text


def give(db: sqlite3.Connection, acc: int, party: int, n: int, direction: str = "debit", amount: int = 10000,
         source: str = "auto") -> int:
    """A row on its own day, given to `party`."""
    tid = add_txn(db, acc, direction=direction, amount=amount, date=f"2026-02-{n:02d}", balance=100000 + n)
    db.execute('UPDATE "transaction" SET party_id = ?, party_source = ? WHERE id = ?', (party, source, tid))
    return tid


def stat(client: TestClient, party: int) -> dict[str, Any]:
    return next(p for p in ok(client.get("/api/parties"))["items"] if p["id"] == party)


def series(db: sqlite3.Connection, acc: int, party: int, amount: int = 50000) -> int:
    return insert(
        db,
        "INSERT INTO recurring_series (account_id, party_id, direction, cadence, expected_amount_paise, status,"
        " created_at) VALUES (?, ?, 'debit', 'monthly', ?, 'suggested', ?)", (acc, party, amount, NOW))


def test_needs_a_session(anon: TestClient) -> None:
    assert anon.get("/api/parties").status_code == 401
    assert anon.patch("/api/parties/1", json={"name": "x"}).status_code == 401
    assert anon.post("/api/parties/1/merge", json={"into": 2}).status_code == 401


# --- list ---

def test_parties_are_listed_by_name_with_rows_and_totals(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    zed = add_party(db, "zed Test", "merchant")
    amy = add_party(db, "Amy Test", "person")
    give(db, acc, amy, 1, "debit", 12345)
    give(db, acc, amy, 2, "debit", 100)
    give(db, acc, amy, 3, "credit", 5000)
    parties.add_alias(db, amy, "vpa", "amy@test", "auto")
    parties.add_alias(db, amy, "name", "Amy Test", "auto")
    items = ok(client.get("/api/parties"))["items"]
    assert [p["name"] for p in items] == ["Amy Test", "Self", "zed Test"]
    assert next(p for p in items if p["id"] == amy) == {
        "id": amy, "kind": "person", "name": "Amy Test", "count": 3, "debit_paise": 12445, "credit_paise": 5000,
        "aliases": 2}
    assert next(p for p in items if p["id"] == zed)["count"] == 0


def test_the_list_can_be_limited_to_one_kind(client: TestClient, db: sqlite3.Connection) -> None:
    add_party(db, "Amy Test", "person")
    add_party(db, "Test Merchant One", "merchant")
    assert [p["name"] for p in ok(client.get("/api/parties", params={"kind": "merchant"}))["items"]] == [
        "Test Merchant One"]
    assert client.get("/api/parties", params={"kind": "bogus"}).status_code == 422


# --- rename ---

def test_rename_trims_and_keeps_everything_else(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    m = add_party(db, "Test Merchant One")
    give(db, acc, m, 1)
    parties.add_alias(db, m, "name", "Test Merchant One", "auto")
    p = ok(client.patch(f"/api/parties/{m}", json={"name": "  Test Shop  "}))
    assert (p["name"], p["kind"], p["count"], p["aliases"]) == ("Test Shop", "merchant", 1, 1)
    assert stat(client, m)["name"] == "Test Shop"


def test_a_blank_or_overlong_name_is_refused(client: TestClient, db: sqlite3.Connection) -> None:
    m = add_party(db)
    for name in ("", "   ", "n" * 101):
        refused(client.patch(f"/api/parties/{m}", json={"name": name}), 400, "bad_name")
    assert stat(client, m)["name"] == "Test Merchant One"


def test_rename_of_a_missing_party_is_404(client: TestClient) -> None:
    refused(client.patch("/api/parties/999", json={"name": "x"}), 404, "unknown_party")


def test_the_user_is_not_renamed_here(client: TestClient, db: sqlite3.Connection) -> None:
    refused(client.patch(f"/api/parties/{self_id(db)}", json={"name": "Someone"}), 400, "self_party")


def test_a_person_cannot_take_the_name_of_another_person_in_any_case(client: TestClient, db: sqlite3.Connection) -> None:
    add_party(db, "Amy Test", "person")
    bob = add_party(db, "Bob Test", "person")
    refused(client.patch(f"/api/parties/{bob}", json={"name": "amy  TEST"}), 409, "name_taken")
    assert stat(client, bob)["name"] == "Bob Test"


def test_a_person_may_change_the_case_of_their_own_name_and_a_merchant_may_share_a_name(
        client: TestClient, db: sqlite3.Connection) -> None:
    amy = add_party(db, "amy test", "person")
    shop = add_party(db, "Test Merchant One")
    assert ok(client.patch(f"/api/parties/{amy}", json={"name": "Amy Test"}))["name"] == "Amy Test"
    assert ok(client.patch(f"/api/parties/{shop}", json={"name": "Amy Test"}))["name"] == "Amy Test"


# --- merge ---

def test_merge_moves_rows_and_aliases_and_removes_the_source(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src = add_party(db, "Test Shop VPA")
    dst = add_party(db, "Amy Test", "person")
    a = give(db, acc, src, 1)
    b = give(db, acc, src, 2, source="manual")
    c = give(db, acc, dst, 3)
    parties.add_alias(db, src, "vpa", "amy@test", "auto")
    parties.add_alias(db, src, "name", "Test Shop VPA", "manual")
    parties.add_alias(db, dst, "name", "Amy Test", "auto")

    out = ok(client.post(f"/api/parties/{src}/merge", json={"into": dst}))

    assert (out["id"], out["name"], out["kind"], out["count"], out["aliases"]) == (dst, "Amy Test", "person", 3, 3)
    assert parties.get_party(db, src) is None
    rows = {r[0]: r[1:] for r in db.execute('SELECT id, party_id, party_source FROM "transaction"')}
    assert rows == {a: (dst, "auto"), b: (dst, "manual"), c: (dst, "auto")}  # a manual choice stays manual
    got = {(x.kind, x.value, x.source) for x in parties.list_aliases(db, dst)}
    assert got == {("vpa", "amy@test", "auto"), ("name", "test shop vpa", "manual"), ("name", "amy test", "auto")}
    assert [p["name"] for p in ok(client.get("/api/people"))["items"]] == ["Amy Test"]
    assert ok(client.get("/api/people"))["items"][0]["count"] == 3


def test_totals_per_party_add_up_before_and_after_a_merge(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src, dst, other = add_party(db, "Source"), add_party(db, "Target"), add_party(db, "Other")
    give(db, acc, src, 1, "debit", 12345)
    give(db, acc, src, 2, "credit", 700)
    give(db, acc, dst, 3, "debit", 1)
    give(db, acc, dst, 4, "credit", 99999)
    give(db, acc, other, 5, "debit", 4000)
    before = {p["id"]: p for p in ok(client.get("/api/parties"))["items"]}

    ok(client.post(f"/api/parties/{src}/merge", json={"into": dst}))

    after = {p["id"]: p for p in ok(client.get("/api/parties"))["items"]}
    assert src not in after
    for key in ("count", "debit_paise", "credit_paise"):
        assert after[dst][key] == before[src][key] + before[dst][key], key
        assert after[other][key] == before[other][key], key
        assert sum(p[key] for p in after.values()) == sum(p[key] for p in before.values()), key
    assert (after[dst]["count"], after[dst]["debit_paise"], after[dst]["credit_paise"]) == (4, 12346, 100699)


def test_a_later_import_of_the_merged_vpa_lands_on_the_target(db: sqlite3.Connection, client: TestClient) -> None:
    src, dst = add_party(db, "Test Shop VPA"), add_party(db, "Amy Test", "person")
    parties.add_alias(db, src, "vpa", "amy@test", "auto")
    ok(client.post(f"/api/parties/{src}/merge", json={"into": dst}))
    found = counterparties.find(db, narration.parse("UPI-AMY TEST-AMY@TEST-UBIN0000001-428157026997-PAYMENT"))
    assert found is not None and found.id == dst


def test_merging_with_a_missing_party_is_404(client: TestClient, db: sqlite3.Connection) -> None:
    m = add_party(db)
    refused(client.post("/api/parties/999/merge", json={"into": m}), 404, "unknown_party")
    refused(client.post(f"/api/parties/{m}/merge", json={"into": 999}), 404, "unknown_party")


def test_a_party_cannot_merge_into_itself(client: TestClient, db: sqlite3.Connection) -> None:
    m = add_party(db)
    refused(client.post(f"/api/parties/{m}/merge", json={"into": m}), 400, "same_party")
    assert parties.get_party(db, m) is not None


def test_the_user_takes_part_in_no_merge(client: TestClient, db: sqlite3.Connection) -> None:
    me, m = self_id(db), add_party(db)
    refused(client.post(f"/api/parties/{me}/merge", json={"into": m}), 400, "self_party")
    refused(client.post(f"/api/parties/{m}/merge", json={"into": me}), 400, "self_party")
    assert parties.get_party(db, me) is not None and parties.get_party(db, m) is not None


def test_a_person_does_not_merge_into_a_non_person(client: TestClient, db: sqlite3.Connection) -> None:
    amy, shop = add_party(db, "Amy Test", "person"), add_party(db)
    refused(client.post(f"/api/parties/{amy}/merge", json={"into": shop}), 400, "person_into_other")
    # the other way, and person into person, are fine
    bob = add_party(db, "Bob Test", "person")
    ok(client.post(f"/api/parties/{shop}/merge", json={"into": amy}))
    ok(client.post(f"/api/parties/{bob}/merge", json={"into": amy}))


def test_recurring_series_follow_the_merge(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src, dst = add_party(db, "Source"), add_party(db, "Target")
    s = series(db, acc, src)
    ok(client.post(f"/api/parties/{src}/merge", json={"into": dst}))
    assert db.execute("SELECT party_id FROM recurring_series WHERE id = ?", (s,)).fetchone()[0] == dst


def test_a_merge_that_would_duplicate_a_recurring_series_is_refused_and_changes_nothing(
        client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src, dst = add_party(db, "Source"), add_party(db, "Target")
    series(db, acc, src)
    series(db, acc, dst)  # same account, direction, cadence and amount
    t = give(db, acc, src, 1)
    refused(client.post(f"/api/parties/{src}/merge", json={"into": dst}), 409, "series_clash")
    assert parties.get_party(db, src) is not None
    assert db.execute('SELECT party_id FROM "transaction" WHERE id = ?', (t,)).fetchone()[0] == src


def test_a_failure_part_way_through_a_merge_leaves_everything_as_it_was(
        client: TestClient, db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    acc = add_account(db)
    src, dst = add_party(db, "Source"), add_party(db, "Target")
    t = give(db, acc, src, 1)
    parties.add_alias(db, src, "vpa", "src@test", "auto")

    def boom(*_: object) -> None:
        raise RuntimeError("disk full")

    monkeypatch.setattr(parties, "delete_party", boom)
    with pytest.raises(RuntimeError):
        client.post(f"/api/parties/{src}/merge", json={"into": dst})
    assert db.execute('SELECT party_id FROM "transaction" WHERE id = ?', (t,)).fetchone()[0] == src
    assert [a.value for a in parties.list_aliases(db, src)] == ["src@test"]
    assert count(db, "party") == 3  # self, source, target
