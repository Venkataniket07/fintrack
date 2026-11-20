"""A No on a possible miss or on an own-payee offer can be taken back; a Yes has its own undo. Invented data."""

import sqlite3
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.repo import transfers as repo
from app.services import transfers as service
from tests.api.test_missed_transfers import ids, pairs, two
from tests.api.test_own_payees import FIRST, SECOND, accounts, alias_of, holder, offered, transfer
from tests.api.test_transfers_api import Miss
from tests.repo.conftest import count


def ok(r: Any) -> Any:
    assert r.status_code == 200, r.text
    return r.json()


# --- a No on a possible miss

def test_taking_a_no_back_asks_about_the_pair_again(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    [(d, c)] = pairs(db, sav, cur, 1)
    service.answer_missed(db, d, c, "no")
    assert service.missed_sample(db) == []
    service.undo_missed_no(db, d, c)
    assert ids(service.missed_sample(db)) == [(d, c)]
    assert repo.label_count(db, repo.MISSED_TRANSFER) == 0


def test_a_pair_can_be_answered_again_after_its_no_is_taken_back(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    [(d, c)] = pairs(db, sav, cur, 1)
    service.answer_missed(db, d, c, "no")
    service.undo_missed_no(db, d, c)
    assert service.answer_missed(db, d, c, "yes") is not None


def test_only_the_named_pair_is_put_back(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    [(d, c), (d2, c2)] = pairs(db, sav, cur, 2)
    service.answer_missed(db, d, c, "no")
    service.answer_missed(db, d2, c2, "no")
    service.undo_missed_no(db, d, c)
    assert ids(service.missed_sample(db)) == [(d, c)]


def test_a_yes_cannot_be_taken_back_this_way(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    [(d, c)] = pairs(db, sav, cur, 1)
    service.answer_missed(db, d, c, "yes")
    with pytest.raises(service.NotANo):
        service.undo_missed_no(db, d, c)
    assert repo.label_count(db, repo.MISSED_TRANSFER) == 1 and count(db, "transfer_link") == 1


def test_a_pair_with_no_answer_has_nothing_to_take_back(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    [(d, c)] = pairs(db, sav, cur, 1)
    with pytest.raises(service.NotAnswered):
        service.undo_missed_no(db, d, c)


# --- a No on an own-payee offer

def test_a_no_names_the_ids_it_was_kept_for(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, FIRST, SECOND)
    answered = service.answer_own_payee(db, holder(db, FIRST), "no")
    assert answered.save_id is None and answered.alias_ids == [alias_of(db, FIRST)]


def test_taking_a_payee_no_back_offers_it_again(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, FIRST, SECOND)
    payee = holder(db, FIRST)
    answered = service.answer_own_payee(db, payee, "no")
    assert payee not in offered(db)
    assert service.undo_own_payee_no(db, answered.alias_ids) == 1
    assert payee in offered(db) and count(db, "review_label") == 0


def test_taking_one_payee_no_back_leaves_another_payees_no(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, FIRST, SECOND)
    first = service.answer_own_payee(db, holder(db, FIRST), "no")
    service.answer_own_payee(db, holder(db, SECOND), "no")
    service.undo_own_payee_no(db, first.alias_ids)
    assert offered(db) == [holder(db, FIRST)]


def test_an_id_with_no_answer_is_ignored(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, FIRST, SECOND)
    assert service.undo_own_payee_no(db, [alias_of(db, FIRST), 9_999]) == 0


def test_only_a_no_is_removed(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, FIRST, SECOND)
    alias = alias_of(db, FIRST)
    repo.set_alias_answer(db, repo.OWN_VPA, alias, "yes")
    assert service.undo_own_payee_no(db, [alias]) == 0
    assert repo.alias_answers(db, repo.OWN_VPA) == {alias: "yes"}


def test_a_yes_names_no_ids(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, FIRST, SECOND)
    assert service.answer_own_payee(db, holder(db, FIRST), "yes").alias_ids == []


# --- the routes

def test_the_undo_routes_need_a_session(anon: TestClient) -> None:
    assert anon.post("/api/transfers/possible-misses/answer/undo", json={}).status_code == 401
    assert anon.post("/api/transfers/own-payees/answer/undo", json={}).status_code == 401


def test_the_api_puts_a_missed_pair_back(client: TestClient, db: sqlite3.Connection) -> None:
    m = Miss(db)
    body = {"debit_transaction_id": m.d, "credit_transaction_id": m.c}
    ok(client.post("/api/transfers/possible-misses/answer", json={**body, "answer": "no"}))
    assert ok(client.get("/api/transfers/possible-misses"))["items"] == []
    assert ok(client.post("/api/transfers/possible-misses/answer/undo", json=body)) == {"answered": 0}
    page = ok(client.get("/api/transfers/possible-misses"))
    assert len(page["items"]) == 1 and page["answered"] == 0


def test_the_api_refuses_to_take_back_a_yes_or_nothing(client: TestClient, db: sqlite3.Connection) -> None:
    m = Miss(db)
    body = {"debit_transaction_id": m.d, "credit_transaction_id": m.c}
    r = client.post("/api/transfers/possible-misses/answer/undo", json=body)
    assert r.status_code == 404 and r.json()["detail"]["code"] == "not_answered"
    ok(client.post("/api/transfers/possible-misses/answer", json={**body, "answer": "yes"}))
    r = client.post("/api/transfers/possible-misses/answer/undo", json=body)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "not_a_no"
    assert count(db, "transfer_link") == 1


def test_the_api_gives_the_ids_of_a_no_and_takes_it_back(client: TestClient, db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, FIRST, SECOND)
    payee = holder(db, FIRST)
    got = ok(client.post("/api/transfers/own-payees/answer", json={"payee_id": payee, "answer": "no"}))
    assert got == {"save_id": None, "alias_ids": [alias_of(db, FIRST)]}
    assert payee not in [i["payee_id"] for i in ok(client.get("/api/transfers/own-payees"))["items"]]
    back = ok(client.post("/api/transfers/own-payees/answer/undo", json={"alias_ids": got["alias_ids"]}))
    assert back == {"restored": 1}
    assert payee in [i["payee_id"] for i in ok(client.get("/api/transfers/own-payees"))["items"]]


def test_the_api_gives_no_ids_for_a_yes(client: TestClient, db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, FIRST, SECOND)
    got = ok(client.post("/api/transfers/own-payees/answer", json={"payee_id": holder(db, FIRST), "answer": "yes"}))
    assert got["alias_ids"] == [] and got["save_id"]


def test_the_api_checks_the_undo_bodies(client: TestClient) -> None:
    assert client.post("/api/transfers/own-payees/answer/undo", json={"alias_ids": "x"}).status_code == 422
    assert client.post("/api/transfers/own-payees/answer/undo", json={"alias_ids": [1], "x": 1}).status_code == 422
    assert client.post("/api/transfers/own-payees/answer/undo", json={"alias_ids": list(range(501))}).status_code == 422
    assert client.post("/api/transfers/possible-misses/answer/undo", json={"debit_transaction_id": 1}).status_code == 422
