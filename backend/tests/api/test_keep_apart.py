""""Keep apart" remembers that two payees offered as one business are not one: the pair is not offered again, a
merge by hand is still allowed, and Undo offers the pair again. The People count in the sidebar is the offers left.
All data is invented."""

import sqlite3
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import entities
from app.entities import Entities, Entity
from app.services import parties as service
from tests.api.test_parties_api import ok
from tests.api.test_same_business import old_payee
from tests.repo.conftest import add_party, count

SHOP = Entity("shopone", "Shop One", "merchant", ("shopone*", "shop.one*"), ("shop one",))


@pytest.fixture(autouse=True)
def known(monkeypatch: pytest.MonkeyPatch) -> Entities:
    got = Entities((SHOP,))
    monkeypatch.setattr(entities, "_active", got)
    monkeypatch.setattr(entities, "_problem", None)
    return got


def three(db: sqlite3.Connection) -> tuple[int, int, int]:
    """Three old payees of one business: a and c are offered into b."""
    a = old_payee(db, "Shop One A", "shopone.a@testbank", rows=1)
    b = old_payee(db, "Shop One B", "shopone.b@testbank", rows=4)
    c = old_payee(db, "Shop One C", "shop.one.c@testbank", rows=2)
    return a, b, c


def offered(db: sqlite3.Connection) -> list[tuple[int, int]]:
    return sorted((s.source.id, s.target.id) for s in service.same_business_suggestions(db))


def waiting(client: TestClient) -> dict[str, int]:
    return ok(client.get("/api/waiting"))


def keep(client: TestClient, a: int, b: int) -> Any:
    return client.post(f"/api/parties/{a}/keep-apart", json={"other": b})


def test_the_pair_kept_apart_is_not_offered_again_and_the_others_still_are(
        client: TestClient, db: sqlite3.Connection) -> None:
    a, b, c = three(db)
    assert offered(db) == sorted([(a, b), (c, b)])
    body = ok(keep(client, a, b))
    assert body == {"id": a, "other": b}
    assert offered(db) == [(c, b)]
    assert [(i["source"]["id"], i["target"]["id"]) for i in ok(client.get("/api/parties/same-business"))["items"]] == [(c, b)]


def test_it_does_not_matter_which_of_the_two_is_named_first(client: TestClient, db: sqlite3.Connection) -> None:
    a, b, c = three(db)
    ok(keep(client, b, a))
    assert offered(db) == [(c, b)]


def test_saying_it_twice_stores_it_once(client: TestClient, db: sqlite3.Connection) -> None:
    a, b, _ = three(db)
    ok(keep(client, a, b))
    ok(keep(client, b, a))
    assert count(db, "party_apart") == 1


def test_a_pair_kept_apart_can_still_be_merged_by_hand(client: TestClient, db: sqlite3.Connection) -> None:
    a, b, _ = three(db)
    ok(keep(client, a, b))
    ok(client.post(f"/api/parties/{a}/merge", json={"into": b}))


def test_undo_offers_the_pair_again(client: TestClient, db: sqlite3.Connection) -> None:
    a, b, c = three(db)
    ok(keep(client, a, b))
    assert ok(client.delete(f"/api/parties/{a}/keep-apart/{b}")) == {"id": a, "other": b}
    assert offered(db) == sorted([(a, b), (c, b)])
    assert count(db, "party_apart") == 0


def test_undo_with_nothing_kept_says_so(client: TestClient, db: sqlite3.Connection) -> None:
    a, b, _ = three(db)
    r = client.delete(f"/api/parties/{a}/keep-apart/{b}")
    assert r.status_code == 404 and r.json()["detail"]["code"] == "not_apart"


@pytest.mark.parametrize("make", ["same", "unknown", "self", "yours"])
def test_it_refuses_what_a_merge_refuses(client: TestClient, db: sqlite3.Connection, make: str) -> None:
    a, b, _ = three(db)
    me = db.execute("SELECT id FROM party WHERE kind = 'self'").fetchone()
    mine = me[0] if me else add_party(db, "Test Self", "self")
    other = {"same": a, "unknown": b + 999, "self": mine, "yours": b}[make]
    if make == "yours":
        db.execute("INSERT INTO link_save (kind, owner_party_id, payee_id, created_at)"
                   " VALUES ('mine', ?, ?, '2026-01-01T00:00:00+00:00')", (mine, b))
    r = keep(client, a, other)
    assert r.status_code in (400, 404, 409)
    assert count(db, "party_apart") == 0


def test_the_answers_need_a_session(anon: TestClient) -> None:
    assert anon.post("/api/parties/1/keep-apart", json={"other": 2}).status_code == 401
    assert anon.delete("/api/parties/1/keep-apart/2").status_code == 401


def test_the_people_count_is_the_offers_waiting(client: TestClient, db: sqlite3.Connection) -> None:
    assert waiting(client) == {"recurring": 0, "transfers": 0, "people": 0}
    a, b, c = three(db)
    assert waiting(client)["people"] == 2
    ok(keep(client, a, b))
    assert waiting(client)["people"] == 1
    ok(client.post(f"/api/parties/{c}/merge", json={"into": b}))
    assert waiting(client)["people"] == 0
    ok(client.delete(f"/api/parties/{a}/keep-apart/{b}"))
    assert waiting(client)["people"] == 1
