"""Payees made before the known-business list are offered as "same business"; nothing merges without a yes. All data
is invented."""

import sqlite3
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import entities
from app.entities import Entities, Entity
from app.repo import parties
from app.services import counterparties
from app.services import links as link_service
from app.services import parties as service
from tests.api.test_entity_payees import add_rows, payee, unresolved, upi
from tests.api.test_merge_undo import merge, snapshot, undo
from tests.api.test_parties_api import give, ok
from tests.repo.conftest import add_account, add_party, count

SHOP = Entity("shopone", "Shop One", "merchant", ("shopone*", "shop.one*"), ("shop one",))
EXAM = Entity("testexam", "Test Exam Board", "exam_body", ("testexam*",), aliases=("exam board of tests",))
PAIR = (SHOP, EXAM)


@pytest.fixture(autouse=True)
def known(monkeypatch: pytest.MonkeyPatch) -> Entities:
    got = Entities(PAIR)
    monkeypatch.setattr(entities, "_active", got)
    monkeypatch.setattr(entities, "_problem", None)
    return got


def old_payee(db: sqlite3.Connection, name: str, vpa: str | None = None, rows: int = 0, kind: str = "merchant") -> int:
    """A payee as an earlier version made it: no business key, known by its UPI ID or its name."""
    p = add_party(db, name, kind)
    if vpa:
        parties.add_alias(db, p, "vpa", vpa, "auto")
    else:
        parties.add_alias(db, p, "name", name, "auto")
    acc = db.execute("SELECT id FROM account LIMIT 1").fetchone()
    acc_id = acc[0] if acc else add_account(db)
    for n in range(rows):
        give(db, acc_id, p, n + 1, amount=1000 + p * 100 + n)
    return p


def offers(db: sqlite3.Connection) -> list[tuple[str, int, int]]:
    return [(s.business_key, s.source.id, s.target.id) for s in service.same_business_suggestions(db)]


def test_two_old_payees_of_one_business_are_offered(db: sqlite3.Connection) -> None:
    a = old_payee(db, "Shop One Orders", "shopone.order@testbank", rows=1)
    b = old_payee(db, "Shop One Pay", "shop.one.pay@othertest", rows=3)
    (s,) = service.same_business_suggestions(db)
    assert (s.business_key, s.business_name) == ("shopone", "Shop One")
    assert (s.source.id, s.target.id) == (a, b)  # the one with more rows stays
    assert (s.source.count, s.target.count) == (1, 3)


def test_a_tie_on_rows_keeps_the_older_payee(db: sqlite3.Connection) -> None:
    a = old_payee(db, "Shop One Orders", "shopone.order@testbank", rows=2)
    b = old_payee(db, "Shop One Pay", "shop.one.pay@othertest", rows=2)
    assert offers(db) == [("shopone", b, a)]


def test_the_business_payee_is_the_one_that_stays(db: sqlite3.Connection) -> None:
    old = old_payee(db, "Shop One Orders", "shopone.order@testbank", rows=5)
    (a,) = add_rows(db, upi("SHOP ONE PAY", "shop.one.pay@othertest", "2"))
    counterparties.resolve_rows(db, [unresolved(db, a)])  # a new import: the business payee, with fewer rows
    business = payee(db, a)
    assert business is not None and business != old
    assert offers(db) == [("shopone", old, business)]


def test_each_old_payee_of_a_business_is_offered_into_the_same_target(db: sqlite3.Connection) -> None:
    a = old_payee(db, "Shop One A", "shopone.a@testbank", rows=1)
    b = old_payee(db, "Shop One B", "shopone.b@testbank", rows=4)
    c = old_payee(db, "Shop One C", "shop.one.c@testbank", rows=2)
    assert sorted(offers(db)) == sorted([("shopone", a, b), ("shopone", c, b)])


def test_two_businesses_are_offered_apart(db: sqlite3.Connection) -> None:
    a = old_payee(db, "Shop One A", "shopone.a@testbank")
    b = old_payee(db, "Shop One B", "shopone.b@testbank")
    c = old_payee(db, "Test Exam A", "testexam.a@testbank", kind="institution")
    d = old_payee(db, "Test Exam B", "testexam.b@testbank", kind="institution")
    assert offers(db) == [("shopone", b, a), ("testexam", d, c)]


def test_a_payee_known_by_a_name_that_is_the_business_is_offered(db: sqlite3.Connection) -> None:
    b = old_payee(db, "Exam Board Of Tests", kind="institution")  # a name alias; its business is the exam board
    c = old_payee(db, "Test Exam Fees", "testexam.fees@testbank", kind="institution")
    assert offers(db) == [("testexam", c, b)]


def test_a_business_with_one_payee_is_not_offered(db: sqlite3.Connection) -> None:
    old_payee(db, "Shop One Orders", "shopone.order@testbank")
    old_payee(db, "Test Exam Fees", "testexam.fees@testbank", kind="institution")
    assert offers(db) == []


def test_payees_that_are_no_known_business_are_not_offered(db: sqlite3.Connection) -> None:
    old_payee(db, "Test Shop Alpha", "alpha@testbank")
    old_payee(db, "Test Shop Beta", "beta@testbank")
    assert offers(db) == []


def test_a_person_is_never_offered(db: sqlite3.Connection) -> None:
    old_payee(db, "Shop One Orders", "shopone.order@testbank")
    old_payee(db, "Shop One Person", "shop.one.person@testbank", kind="person")
    assert offers(db) == []


def test_a_payee_marked_as_yours_is_not_offered(db: sqlite3.Connection) -> None:
    a = old_payee(db, "Shop One A", "shopone.a@testbank")
    old_payee(db, "Shop One B", "shopone.b@testbank")
    link_service.mark_mine(db, a)
    assert offers(db) == []


def test_a_payee_that_fits_two_businesses_is_left_out(db: sqlite3.Connection) -> None:
    both = old_payee(db, "Shop One Orders", "shopone.order@testbank")
    parties.add_alias(db, both, "vpa", "testexam.fees@testbank", "auto")
    old_payee(db, "Shop One B", "shopone.b@testbank")
    old_payee(db, "Test Exam Fees", "testexam.fees2@testbank", kind="institution")
    assert offers(db) == []


def test_a_merged_payee_is_not_offered_again(db: sqlite3.Connection, client: TestClient) -> None:
    a = old_payee(db, "Shop One A", "shopone.a@testbank")
    b = old_payee(db, "Shop One B", "shopone.b@testbank")
    c = old_payee(db, "Shop One C", "shopone.c@testbank", rows=1)
    merge(client, a, c)
    assert offers(db) == [("shopone", b, c)]


def test_listing_writes_nothing(db: sqlite3.Connection) -> None:
    old_payee(db, "Shop One A", "shopone.a@testbank", rows=1)
    old_payee(db, "Shop One B", "shopone.b@testbank", rows=2)
    before = snapshot(db)
    parties_before = count(db, "party")
    assert service.same_business_suggestions(db)
    assert snapshot(db) == before and count(db, "party") == parties_before and count(db, "party_merge") == 0


def test_a_yes_is_the_ordinary_merge_and_undo_brings_the_offer_back(db: sqlite3.Connection, client: TestClient) -> None:
    a = old_payee(db, "Shop One A", "shopone.a@testbank", rows=1)
    b = old_payee(db, "Shop One B", "shopone.b@testbank", rows=2)
    before = snapshot(db)
    (s,) = service.same_business_suggestions(db)
    m = merge(client, s.source.id, s.target.id)
    assert offers(db) == []
    assert {al.value for al in parties.list_aliases(db, b)} == {"shopone.a@testbank", "shopone.b@testbank"}
    undo(client, m)
    assert snapshot(db) == before
    assert offers(db) == [("shopone", a, b)]


def test_nothing_is_merged_by_a_new_import_or_a_backfill(db: sqlite3.Connection) -> None:
    old_payee(db, "Shop One A", "shopone.a@testbank", rows=1)
    old_payee(db, "Shop One B", "shopone.b@testbank", rows=1)
    add_rows(db, upi("SHOP ONE NEW", "shop.one.new@testbank", "3"))
    counterparties.backfill(db)
    assert count(db, "party_merge") == 0 and db.execute(
        "SELECT count(*) FROM party WHERE merged_into_id IS NOT NULL").fetchone()[0] == 0


def test_without_the_list_nothing_is_offered(db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    old_payee(db, "Shop One A", "shopone.a@testbank")
    old_payee(db, "Shop One B", "shopone.b@testbank")
    monkeypatch.setattr(entities, "_active", Entities(()))
    assert offers(db) == []


def test_the_offers_are_listed_over_the_api(client: TestClient, db: sqlite3.Connection) -> None:
    a = old_payee(db, "Shop One A", "shopone.a@testbank", rows=1)
    b = old_payee(db, "Shop One B", "shopone.b@testbank", rows=2)
    body: Any = ok(client.get("/api/parties/same-business"))
    (item,) = body["items"]
    assert item["business_key"] == "shopone" and item["business_name"] == "Shop One"
    assert (item["source"]["id"], item["target"]["id"]) == (a, b)
    assert item["source"]["count"] == 1 and item["target"]["name"] == "Shop One B"
    ok(client.post(f"/api/parties/{a}/merge", json={"into": b}))
    assert ok(client.get("/api/parties/same-business"))["items"] == []


def test_the_list_needs_a_session(anon: TestClient) -> None:
    assert anon.get("/api/parties/same-business").status_code == 401


def test_a_business_offer_carries_a_score_and_its_reason(client: TestClient, db: sqlite3.Connection) -> None:
    old_payee(db, "Shop One Orders", "shopone.order@testbank", rows=1)
    old_payee(db, "Shop One Pay", "shop.one.pay@othertest", rows=3)
    (s,) = service.same_business_suggestions(db)
    assert s.score == 80 and [(r.points, r.text) for r in s.reasons] == [(80, "Both are old payees of Shop One")]
    (item,) = ok(client.get("/api/parties/same-business"))["items"]
    assert item["score"] == 80 and item["reasons"][0]["text"] == "Both are old payees of Shop One"
