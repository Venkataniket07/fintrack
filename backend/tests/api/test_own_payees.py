"""Payees offered as "is this you?": the payees on the confirmed transfers between the user's accounts. A yes marks the
payee as the user's own, a no is kept and the payee is never offered again; the marked payees are listed with the save
that undoes them. All data is invented."""

import sqlite3
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.repo import links as links_repo
from app.repo import transactions as txn_repo
from app.services import counterparties
from app.services import links as link_service
from app.services import transfers as service
from tests.repo.conftest import add_account, add_link, add_party, add_txn, count, self_id

OUT = "UPI-TEST SAVINGS SIDE-{vpa}-TEST0000001-6123456789{n:02d}-SELF"
IN = "UPI-TEST CURRENT SIDE-{vpa}-TEST0000002-6123456790{n:02d}-SELF"
FIRST = "first.one@oktest"
SECOND = "second.one@oktest"


def accounts(db: sqlite3.Connection) -> tuple[int, int]:
    return add_account(db), add_account(db, "current", "Test Current", "indian_bank")


def transfer(db: sqlite3.Connection, sav: int, cur: int, out_vpa: str | None, in_vpa: str | None, n: int = 1,
             status: str = "confirmed", month: int = 1) -> int:
    """A debit on `sav` and a credit on `cur` of one amount, linked with `status`, resolved as an import resolves them."""
    amount = 1_000 * (month * 10 + n)
    d = add_txn(db, sav, "debit", amount, f"2026-{month:02d}-0{n}", narration=OUT.format(vpa=out_vpa or "x", n=n)
                if out_vpa else "ATM-TEST CASH")
    c = add_txn(db, cur, "credit", amount, f"2026-{month:02d}-0{n}", narration=IN.format(vpa=in_vpa or "x", n=n)
                if in_vpa else "NEFT-TEST SALARY")
    counterparties.resolve_rows(db, [t for i in (d, c) if (t := txn_repo.get_transaction(db, i)) is not None])
    return add_link(db, sav, cur, amount, d, c, status)


def holder(db: sqlite3.Connection, vpa: str) -> int:
    return int(db.execute("SELECT party_id FROM party_alias WHERE kind = 'vpa' AND value = ?", (vpa,)).fetchone()[0])


def alias_of(db: sqlite3.Connection, vpa: str) -> int:
    return int(db.execute("SELECT id FROM party_alias WHERE kind = 'vpa' AND value = ?", (vpa,)).fetchone()[0])


def offered(db: sqlite3.Connection) -> list[int]:
    return [o.payee_id for o in service.own_payee_offers(db)]


def test_each_payee_on_a_confirmed_transfer_is_offered_once_with_its_transfers(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, FIRST, SECOND)
    got = service.own_payee_offers(db)
    assert {(o.payee_id, o.transfers, o.last_date) for o in got} == {
        (holder(db, FIRST), 1, "2026-01-01"), (holder(db, SECOND), 1, "2026-01-01")}
    assert all(o.payee_name for o in got)


def test_a_payee_with_two_ids_counts_each_transfer_once_and_the_most_seen_come_first(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    other = "other.one@oktest"
    transfer(db, sav, cur, FIRST, None, n=1)
    transfer(db, sav, cur, FIRST, None, n=2, month=3)
    transfer(db, sav, cur, other, None, n=3, month=2)
    db.execute("UPDATE party_alias SET party_id = ? WHERE kind = 'vpa' AND value = ?", (holder(db, FIRST), other))
    transfer(db, sav, cur, SECOND, None, n=4, month=4)
    got = service.own_payee_offers(db)
    assert [(o.payee_id, o.transfers) for o in got][0] == (holder(db, FIRST), 3)
    assert got[0].last_date == "2026-03-02"
    assert [o.payee_id for o in got].count(holder(db, FIRST)) == 1


def test_only_confirmed_two_sided_transfers_are_looked_at(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, "sug.one@oktest", None, n=1, status="suggested")
    transfer(db, sav, cur, "rej.one@oktest", None, n=2, status="rejected")
    assert offered(db) == []


def test_listing_offers_writes_nothing(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, FIRST, SECOND)
    service.own_payee_offers(db)
    assert count(db, "clue_owner") == 0 and count(db, "review_label") == 0 and count(db, "link_save") == 0


def test_a_yes_marks_the_payee_as_yours_and_it_is_listed_with_its_undo(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, FIRST, SECOND)
    payee = holder(db, FIRST)
    save_id = service.answer_own_payee(db, payee, "yes").save_id
    assert save_id is not None and links_repo.is_marked_mine(db, payee)
    assert payee not in offered(db)
    assert [(m.payee_id, m.save_id) for m in link_service.marked_mine(db)] == [(payee, save_id)]


def test_undo_takes_a_yes_back_and_the_payee_is_offered_again(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, FIRST, SECOND)
    payee = holder(db, FIRST)
    save_id = service.answer_own_payee(db, payee, "yes").save_id
    assert save_id is not None
    link_service.undo(db, save_id)
    assert payee in offered(db) and link_service.marked_mine(db) == []


def test_a_no_is_kept_and_the_payee_is_never_asked_again(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, FIRST, SECOND)
    payee = holder(db, FIRST)
    assert service.answer_own_payee(db, payee, "no").save_id is None
    assert offered(db) == [holder(db, SECOND)]
    with pytest.raises(service.NotOffered):
        service.answer_own_payee(db, payee, "yes")
    assert link_service.marked_mine(db) == [] and count(db, "link_save") == 0


def test_a_no_covers_an_id_the_payee_gains_later(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    first_link = transfer(db, sav, cur, FIRST, None)
    payee = holder(db, FIRST)
    service.answer_own_payee(db, payee, "no")
    db.execute("UPDATE transfer_link SET status = 'rejected' WHERE id = ?", (first_link,))  # the refused ID is no longer seen
    later = "later.one@oktest"
    transfer(db, sav, cur, later, None, n=2)
    db.execute("UPDATE party_alias SET party_id = ? WHERE kind = 'vpa' AND value = ?", (payee, later))
    assert payee not in offered(db)


def test_a_payee_that_had_an_id_refused_one_by_one_is_not_offered(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, FIRST, SECOND)
    service.answer_own_vpa(db, alias_of(db, FIRST), "no")
    assert offered(db) == [holder(db, SECOND)]


def test_a_payee_with_an_id_a_person_owns_is_never_offered(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, FIRST, SECOND)
    person = add_party(db, "Test Person", "person")
    save_id = links_repo.create_save(db, "link", person)
    links_repo.set_owner(db, alias_of(db, FIRST), person, save_id)
    assert offered(db) == [holder(db, SECOND)]
    with pytest.raises(service.NotOffered):
        service.answer_own_payee(db, holder(db, FIRST), "yes")


def test_a_person_and_the_user_are_never_offered_as_payees(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, FIRST, SECOND)
    person = add_party(db, "Test Person", "person")
    db.execute("UPDATE party_alias SET party_id = ? WHERE kind = 'vpa' AND value = ?", (person, FIRST))
    assert offered(db) == [holder(db, SECOND)]
    db.execute("UPDATE party_alias SET party_id = ? WHERE kind = 'vpa' AND value = ?", (self_id(db), SECOND))
    assert offered(db) == []


def test_a_payee_that_was_merged_is_offered_under_the_one_it_became(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, FIRST, None)
    gone = holder(db, FIRST)
    kept = add_party(db, "Test Kept Payee")
    db.execute("UPDATE party SET merged_into_id = ? WHERE id = ?", (kept, gone))
    assert offered(db) == [kept]
    assert service.answer_own_payee(db, kept, "yes").save_id is not None


@pytest.mark.parametrize("which", ["unknown", "not_on_a_transfer"])
def test_a_payee_that_is_not_on_the_list_is_refused_and_nothing_is_stored(db: sqlite3.Connection, which: str) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, FIRST, SECOND)
    payee = 9_999 if which == "unknown" else add_party(db, "Test Shop Z")
    with pytest.raises(service.NotOffered):
        service.answer_own_payee(db, payee, "yes")
    assert count(db, "review_label") == 0 and count(db, "link_save") == 0


@pytest.mark.parametrize("how", ["skip", "", "YES"])
def test_only_yes_and_no_are_answers(db: sqlite3.Connection, how: str) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, FIRST, SECOND)
    with pytest.raises(service.InvalidAnswer):
        service.answer_own_payee(db, holder(db, FIRST), how)
    assert count(db, "review_label") == 0 and count(db, "link_save") == 0


def test_a_list_of_marked_payees_leaves_out_one_that_was_undone_and_names_the_rest(db: sqlite3.Connection) -> None:
    first, second = add_party(db, "Test Shop One"), add_party(db, "Test Shop Two")
    a = link_service.mark_mine(db, first).save_id
    link_service.mark_mine(db, second)
    link_service.undo(db, a)
    got = link_service.marked_mine(db)
    assert [(m.payee_id, m.payee_name) for m in got] == [(second, "Test Shop Two")]
    assert got[0].saved_at


# --- API ---

def ok(r: Any, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def test_the_api_needs_a_session(anon: TestClient) -> None:
    assert anon.get("/api/transfers/own-payees").status_code == 401
    assert anon.post("/api/transfers/own-payees/answer", json={"payee_id": 1, "answer": "no"}).status_code == 401
    assert anon.get("/api/people/mine").status_code == 401


def test_the_api_lists_the_offers_and_a_yes_returns_the_save_to_undo(client: TestClient, db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, FIRST, SECOND)
    items = ok(client.get("/api/transfers/own-payees"))["items"]
    assert {"payee_id", "payee_name", "transfers", "last_date"} == set(items[0])
    payee = holder(db, FIRST)
    got = ok(client.post("/api/transfers/own-payees/answer", json={"payee_id": payee, "answer": "yes"}))
    assert got["save_id"]
    mine = ok(client.get("/api/people/mine"))["items"]
    assert [(m["payee_id"], m["save_id"]) for m in mine] == [(payee, got["save_id"])]
    assert {"payee_id", "payee_name", "save_id", "saved_at"} == set(mine[0])
    ok(client.post(f"/api/people/links/{got['save_id']}/undo"))
    assert ok(client.get("/api/people/mine"))["items"] == []
    assert payee in [i["payee_id"] for i in ok(client.get("/api/transfers/own-payees"))["items"]]


def test_the_api_keeps_a_no_and_refuses_the_payee_after_it(client: TestClient, db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, FIRST, SECOND)
    payee = holder(db, FIRST)
    assert ok(client.post("/api/transfers/own-payees/answer", json={"payee_id": payee, "answer": "no"}))["save_id"] is None
    r = client.post("/api/transfers/own-payees/answer", json={"payee_id": payee, "answer": "yes"})
    assert r.status_code == 404 and r.json()["detail"]["code"] == "not_offered"
    assert [i["payee_id"] for i in ok(client.get("/api/transfers/own-payees"))["items"]] == [holder(db, SECOND)]


def test_the_api_refuses_a_payee_that_is_not_offered_and_a_bad_answer(client: TestClient, db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, FIRST, SECOND)
    r = client.post("/api/transfers/own-payees/answer", json={"payee_id": 9_999, "answer": "yes"})
    assert r.status_code == 404 and r.json()["detail"]["code"] == "not_offered"
    r = client.post("/api/transfers/own-payees/answer", json={"payee_id": holder(db, FIRST), "answer": "skip"})
    assert r.status_code == 422
    assert count(db, "review_label") == 0 and count(db, "link_save") == 0


def test_the_old_per_id_routes_are_gone(client: TestClient) -> None:
    assert client.get("/api/transfers/own-upi-ids").status_code != 200
    assert client.post("/api/transfers/own-upi-ids/answer", json={"alias_id": 1, "answer": "no"}).status_code != 200
