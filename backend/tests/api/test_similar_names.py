"""Payees whose names fit are offered for a merge, people and shops alike; nothing merges without a yes, and a pair
already offered as one business is not offered twice. All data is invented."""

import sqlite3
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import entities
from app.entities import Entities, Entity
from app.services import links as link_service
from app.services import parties as service
from tests.api.test_merge_undo import merge, snapshot, undo
from tests.api.test_parties_api import give, ok
from tests.api.test_same_business import old_payee
from tests.repo.conftest import add_account, add_party, count

SHOP = Entity("shopone", "Shop One", "merchant", ("shopone*", "shop.one*"), ("shop one",))


@pytest.fixture(autouse=True)
def known(monkeypatch: pytest.MonkeyPatch) -> Entities:
    got = Entities((SHOP,))
    monkeypatch.setattr(entities, "_active", got)
    monkeypatch.setattr(entities, "_problem", None)
    return got


def payee(db: sqlite3.Connection, name: str, rows: int = 0, kind: str = "person") -> int:
    p = add_party(db, name, kind)
    acc = db.execute("SELECT id FROM account LIMIT 1").fetchone()
    acc_id = acc[0] if acc else add_account(db)
    for n in range(rows):
        give(db, acc_id, p, n + 1, amount=1000 + p * 100 + n)
    return p


def offers(db: sqlite3.Connection) -> list[tuple[int, int, int]]:
    return [(s.source.id, s.target.id, s.level) for s in service.similar_name_suggestions(db)]


def test_two_people_of_one_name_are_offered_into_the_one_with_more_rows(db: sqlite3.Connection) -> None:
    a = payee(db, "Ravi Kumar", rows=1)
    b = payee(db, "ravi  kumar", rows=3)
    (s,) = service.similar_name_suggestions(db)
    assert (s.source.id, s.target.id, s.level) == (a, b, 1)
    assert (s.source.count, s.target.count) == (1, 3)


def test_a_tie_on_rows_keeps_the_older_payee(db: sqlite3.Connection) -> None:
    a = payee(db, "Ravi Kumar", rows=2)
    b = payee(db, "Ravi Kumar", rows=2)
    assert offers(db) == [(b, a, 1)]


@pytest.mark.parametrize("first, second", [
    ("Ravi Kumar", "Kumar Ravi"), ("Ravi Kumar", "R Kumar"), ("Ravina Shah", "Ravina Shha")])
def test_a_close_name_is_offered_at_level_two(db: sqlite3.Connection, first: str, second: str) -> None:
    a, b = payee(db, first, rows=1), payee(db, second, rows=2)
    assert offers(db) == [(a, b, 2)]


@pytest.mark.parametrize("first, second", [("Ravi Kumar", "Ravi Sharma"), ("Ravi Kumar", "Meena Iyer"), ("Asha", "Ashu")])
def test_a_weak_fit_is_not_offered(db: sqlite3.Connection, first: str, second: str) -> None:
    payee(db, first)
    payee(db, second)
    assert offers(db) == []


def test_shops_and_banks_are_offered_like_people(db: sqlite3.Connection) -> None:
    a = payee(db, "Test Grocer One", kind="merchant", rows=1)
    b = payee(db, "TEST GROCER ONE", kind="merchant", rows=2)
    c = payee(db, "Test Bank Ltd", kind="institution")
    d = payee(db, "Test Bank Ltd.", kind="institution")
    assert sorted(offers(db)) == sorted([(a, b, 1), (d, c, 1)])


def test_only_payees_of_one_kind_are_offered_together(db: sqlite3.Connection) -> None:
    payee(db, "Ravi Kumar", kind="person")
    payee(db, "Ravi Kumar", kind="merchant")
    assert offers(db) == []


def test_the_user_is_never_offered(db: sqlite3.Connection) -> None:
    me = db.execute("SELECT id FROM party WHERE kind = 'self'").fetchone()
    name = db.execute("SELECT name FROM party WHERE id = ?", (me[0],)).fetchone()[0] if me else "Test User"
    if not me:
        payee(db, name, kind="self")
    payee(db, name, kind="person")
    assert offers(db) == []


def test_a_payee_marked_as_yours_is_not_offered(db: sqlite3.Connection) -> None:
    a = payee(db, "Test Grocer One", kind="merchant")
    payee(db, "Test Grocer One", kind="merchant")
    link_service.mark_mine(db, a)
    assert offers(db) == []


def test_a_pair_already_offered_as_one_business_is_not_offered_again(db: sqlite3.Connection) -> None:
    # "Shop One A", "B" and "C" are a letter apart, but the business offer already covers all three
    old_payee(db, "Shop One A", "shopone.a@testbank", rows=1)
    old_payee(db, "Shop One B", "shopone.b@testbank", rows=4)
    old_payee(db, "Shop One C", "shop.one.c@testbank", rows=2)
    assert len(service.same_business_suggestions(db)) == 2
    assert offers(db) == []


def test_keeping_a_business_pair_apart_does_not_bring_it_back_as_a_name_offer(
        client: TestClient, db: sqlite3.Connection) -> None:
    a = old_payee(db, "Shop One A", "shopone.a@testbank", rows=1)
    b = old_payee(db, "Shop One B", "shopone.b@testbank", rows=4)
    c = old_payee(db, "Shop One C", "shop.one.c@testbank", rows=2)
    ok(client.post(f"/api/parties/{a}/keep-apart", json={"other": b}))
    assert offers(db) == []
    assert [(s.source.id, s.target.id) for s in service.same_business_suggestions(db)] == [(c, b)]


def test_a_pair_outside_the_business_is_still_offered(db: sqlite3.Connection) -> None:
    old_payee(db, "Shop One A", "shopone.a@testbank", rows=1)
    old_payee(db, "Shop One B", "shopone.b@testbank", rows=4)
    x = payee(db, "Shop One Cafe", kind="merchant")
    y = payee(db, "Shop One Cafe", kind="merchant", rows=2)
    assert offers(db) == [(x, y, 1)]


def test_a_pair_kept_apart_is_not_offered_and_undo_offers_it_again(client: TestClient, db: sqlite3.Connection) -> None:
    a, b = payee(db, "Ravi Kumar", rows=1), payee(db, "Ravi Kumar", rows=2)
    ok(client.post(f"/api/parties/{b}/keep-apart", json={"other": a}))
    assert offers(db) == []
    ok(client.delete(f"/api/parties/{a}/keep-apart/{b}"))
    assert offers(db) == [(a, b, 1)]


def test_a_yes_is_the_ordinary_merge_and_undo_brings_the_offer_back(client: TestClient, db: sqlite3.Connection) -> None:
    a, b = payee(db, "Ravi Kumar", rows=1), payee(db, "Kumar Ravi", rows=2)
    before = snapshot(db)
    (s,) = service.similar_name_suggestions(db)
    m = merge(client, s.source.id, s.target.id)
    assert offers(db) == []
    undo(client, m)
    assert snapshot(db) == before
    assert offers(db) == [(a, b, 2)]


def test_three_of_one_name_leave_the_pairs_not_yet_decided(client: TestClient, db: sqlite3.Connection) -> None:
    a, b, c = payee(db, "Ravi Kumar", rows=1), payee(db, "Ravi Kumar", rows=2), payee(db, "Ravi Kumar", rows=3)
    assert sorted(offers(db)) == sorted([(a, b, 1), (a, c, 1), (b, c, 1)])
    merge(client, a, c)
    assert offers(db) == [(b, c, 1)]


def test_listing_writes_nothing(db: sqlite3.Connection) -> None:
    payee(db, "Ravi Kumar", rows=1)
    payee(db, "Ravi Kumar", rows=2)
    before, parties_before = snapshot(db), count(db, "party")
    assert service.similar_name_suggestions(db)
    assert snapshot(db) == before and count(db, "party") == parties_before and count(db, "party_merge") == 0


def test_the_offers_are_listed_over_the_api(client: TestClient, db: sqlite3.Connection) -> None:
    a, b = payee(db, "Ravi Kumar", rows=1), payee(db, "R Kumar", rows=2)
    body: Any = ok(client.get("/api/parties/similar-names"))
    (item,) = body["items"]
    assert item["level"] == 2
    assert (item["source"]["id"], item["target"]["id"]) == (a, b)
    assert item["source"]["name"] == "Ravi Kumar" and item["target"]["count"] == 2
    ok(client.post(f"/api/parties/{a}/merge", json={"into": b}))
    assert ok(client.get("/api/parties/similar-names"))["items"] == []


def test_the_list_needs_a_session(anon: TestClient) -> None:
    assert anon.get("/api/parties/similar-names").status_code == 401


def test_the_people_count_adds_both_kinds_of_offer(client: TestClient, db: sqlite3.Connection) -> None:
    old_payee(db, "Shop One A", "shopone.a@testbank", rows=1)
    old_payee(db, "Shop One B", "shopone.b@testbank", rows=2)
    assert ok(client.get("/api/waiting"))["people"] == 1
    payee(db, "Ravi Kumar")
    payee(db, "Ravi Kumar")
    assert ok(client.get("/api/waiting"))["people"] == 2


@pytest.mark.parametrize("first, second, score, text", [
    ("Ravi Kumar", "ravi  kumar", 70, "The names are the same once case, spaces and titles are ignored"),
    ("Ravi Kumar", "Kumar Ravi", 55, "The same words in another order"),
    ("Ravi Kumar", "R Kumar", 50, "One name has an initial where the other has the whole word"),
    ("Ravina Shah", "Ravina Shha", 40, "The names differ by one letter"),
])
def test_an_offer_carries_a_score_and_the_reason_with_its_points(db: sqlite3.Connection, first: str, second: str,
                                                                 score: int, text: str) -> None:
    payee(db, first, rows=1)
    payee(db, second, rows=2)
    (s,) = service.similar_name_suggestions(db)
    assert s.score == score
    assert [(r.points, r.text) for r in s.reasons] == [(score, text)]


def test_the_list_sends_the_score_and_reasons(client: TestClient, db: sqlite3.Connection) -> None:
    payee(db, "Ravi Kumar", rows=1)
    payee(db, "Kumar Ravi", rows=2)
    (item,) = ok(client.get("/api/parties/similar-names"))["items"]
    assert item["score"] == 55
    assert item["reasons"] == [{"points": 55, "text": "The same words in another order"}]
