"""The UPI IDs seen on confirmed transfers, offered as "is this your own?": a yes makes the ID yours in the clue-owner
list, a no is kept and never asked again, the answers go in review_label. All data is invented."""

import sqlite3
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.repo import links as links_repo
from app.repo import transactions as txn_repo
from app.repo import transfers as repo
from app.services import counterparties
from app.services import links as link_service
from app.services import parties as party_service
from app.services import transfers as service
from tests.repo.conftest import add_account, add_link, add_party, add_txn, count, self_id

OUT = "UPI-TEST SAVINGS SIDE-{vpa}-TEST0000001-6123456789{n:02d}-SELF"
IN = "UPI-TEST CURRENT SIDE-{vpa}-TEST0000002-6123456790{n:02d}-SELF"
MINE = "my.one@oktest"
OTHER = "my.two@oktest"


def accounts(db: sqlite3.Connection) -> tuple[int, int]:
    return add_account(db), add_account(db, "current", "Test Current", "indian_bank")


def transfer(db: sqlite3.Connection, sav: int, cur: int, out_vpa: str | None, in_vpa: str | None, n: int = 1,
             status: str = "confirmed", month: int = 1) -> int:
    """A debit on `sav` and a credit on `cur` of one amount, linked with `status`, resolved as an import resolves them.
    The id of the link."""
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


def offered(db: sqlite3.Connection) -> list[str]:
    return [o.vpa for o in service.own_vpa_offers(db)]


def owners(db: sqlite3.Connection) -> list[tuple[str, int]]:
    return [tuple(r) for r in db.execute(
        "SELECT a.value, o.owner_party_id FROM clue_owner o JOIN party_alias a ON a.id = o.alias_id ORDER BY a.value")]


def test_the_ids_on_both_sides_of_a_confirmed_transfer_are_offered_with_who_holds_them(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, MINE, OTHER)
    got = service.own_vpa_offers(db)
    assert [(o.vpa, o.transfers) for o in got] == [(MINE, 1), (OTHER, 1)]
    assert got[0].alias_id == alias_of(db, MINE) and got[0].payee_id == holder(db, MINE)
    assert got[0].payee_name and got[0].last_date == "2026-01-01"


def test_an_id_is_counted_once_per_transfer_and_the_most_seen_come_first(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, OTHER, OTHER, n=1)  # on both sides of one transfer: one transfer
    transfer(db, sav, cur, MINE, None, n=2)
    transfer(db, sav, cur, MINE, None, n=3, month=3)
    got = service.own_vpa_offers(db)
    assert [(o.vpa, o.transfers) for o in got] == [(MINE, 2), (OTHER, 1)]
    assert got[0].last_date == "2026-03-03"


def test_only_confirmed_two_sided_transfers_are_looked_at(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, "sug.one@oktest", None, n=1, status="suggested")
    transfer(db, sav, cur, "rej.one@oktest", None, n=2, status="rejected")
    d = add_txn(db, sav, "debit", 7_000, "2026-02-01", narration=OUT.format(vpa="one.sided@oktest", n=9))
    c = add_txn(db, cur, "credit", 8_000, "2026-02-02", narration=IN.format(vpa="plain.one@oktest", n=8))  # in no link
    counterparties.resolve_rows(db, [t for i in (d, c) if (t := txn_repo.get_transaction(db, i)) is not None])
    add_link(db, sav, add_account(db, "cash", "Test Cash", None), 7_000, debit_txn=d, status="confirmed")
    assert {"one.sided@oktest", "plain.one@oktest"} <= {a for (a,) in db.execute("SELECT value FROM party_alias")}
    assert offered(db) == []


def test_listing_offers_writes_nothing(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, MINE, OTHER)
    service.own_vpa_offers(db)
    service.run_matcher(db)
    assert count(db, "clue_owner") == 0 and count(db, "review_label") == 0 and count(db, "link_save") == 0


def test_a_yes_makes_the_id_yours_even_when_a_payee_holds_it(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, MINE, OTHER)
    payee = holder(db, MINE)
    answered = service.answer_own_vpa(db, alias_of(db, MINE), "yes")
    assert answered.save_id is not None
    assert owners(db) == [(MINE, self_id(db))]
    assert holder(db, MINE) == payee  # the payee keeps its clue and its rows
    assert tuple(db.execute("SELECT kind, answer FROM review_label").fetchone()) == ("own_vpa", "yes")
    assert offered(db) == [OTHER]  # an ID that is yours is not asked about again


def test_a_yes_changes_no_payee_total_or_series(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, MINE, OTHER)
    before = db.execute('SELECT id, party_id, party_source, person_id, person_source FROM "transaction" ORDER BY id').fetchall()
    parties_before = count(db, "party")
    service.answer_own_vpa(db, alias_of(db, MINE), "yes")
    assert db.execute('SELECT id, party_id, party_source, person_id, person_source FROM "transaction" ORDER BY id').fetchall() == before
    assert count(db, "party") == parties_before and count(db, "link_save") == 1
    assert links_repo.is_marked_mine(db, holder(db, MINE)) is False  # the payee is not hidden


def test_undo_takes_a_yes_back_and_the_id_can_be_answered_again(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, MINE, OTHER)
    first = service.answer_own_vpa(db, alias_of(db, MINE), "yes")
    assert first.save_id is not None
    undone = link_service.undo(db, first.save_id)
    assert undone.owners_removed == 1 and owners(db) == []
    assert offered(db) == [MINE, OTHER]
    second = service.answer_own_vpa(db, alias_of(db, MINE), "yes")
    assert second.save_id not in (None, first.save_id) and owners(db) == [(MINE, self_id(db))]
    assert count(db, "review_label") == 1  # one answer for the ID, the newest


def test_a_no_is_kept_and_the_id_is_never_asked_again(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, MINE, OTHER)
    assert service.answer_own_vpa(db, alias_of(db, MINE), "no").save_id is None
    assert owners(db) == [] and offered(db) == [OTHER]
    with pytest.raises(service.AlreadyAnswered):
        service.answer_own_vpa(db, alias_of(db, MINE), "yes")
    assert owners(db) == [] and count(db, "review_label") == 1


def test_a_no_survives_the_rows_it_was_seen_on_and_new_ones_that_carry_the_id(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    first = transfer(db, sav, cur, MINE, None, n=1)
    service.answer_own_vpa(db, alias_of(db, MINE), "no")
    link = repo.get_link(db, first)
    assert link is not None and link.debit_txn_id is not None and link.credit_txn_id is not None
    repo.delete_link(db, first)  # an undone import takes the link and then the rows
    db.execute('DELETE FROM "transaction" WHERE id IN (?, ?)', (link.debit_txn_id, link.credit_txn_id))
    transfer(db, sav, cur, MINE, None, n=2, month=2)  # an older or newer statement carries the ID again
    assert offered(db) == [] and count(db, "review_label") == 1


def test_a_person_s_upi_id_is_never_offered_or_read_as_yours(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, MINE, OTHER)
    person = add_party(db, "Test Person", "person")
    save_id = links_repo.create_save(db, "link", person)
    links_repo.set_owner(db, alias_of(db, MINE), person, save_id)
    assert offered(db) == [OTHER]
    with pytest.raises(service.NotOffered):
        service.answer_own_vpa(db, alias_of(db, MINE), "yes")
    assert owners(db) == [(MINE, person)] and count(db, "review_label") == 0


def test_an_id_held_by_a_person_is_not_offered(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, MINE, OTHER)
    person = add_party(db, "Test Person", "person")
    db.execute("UPDATE party_alias SET party_id = ? WHERE kind = 'vpa' AND value = ?", (person, MINE))
    assert offered(db) == [OTHER]
    with pytest.raises(service.NotOffered):
        service.answer_own_vpa(db, alias_of(db, MINE), "yes")


def test_an_id_the_user_already_owns_is_not_offered(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, MINE, OTHER)
    save_id = links_repo.create_save(db, "mine", self_id(db))
    links_repo.set_owner(db, alias_of(db, MINE), self_id(db), save_id)
    assert offered(db) == [OTHER]
    with pytest.raises(service.NotOffered):
        service.answer_own_vpa(db, alias_of(db, MINE), "no")
    assert count(db, "review_label") == 0


@pytest.mark.parametrize("which", ["unknown", "not_on_a_transfer"])
def test_an_id_that_is_not_on_the_list_is_refused_and_nothing_is_stored(db: sqlite3.Connection, which: str) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, MINE, OTHER)
    alias_id = 9_999 if which == "unknown" else alias_of(db, add_txn_vpa(db, "Test Shop Z", "shop.z@oktest"))
    with pytest.raises(service.NotOffered):
        service.answer_own_vpa(db, alias_id, "yes")
    assert owners(db) == [] and count(db, "review_label") == 0 and count(db, "link_save") == 0


def add_txn_vpa(db: sqlite3.Connection, name: str, vpa: str) -> str:
    party = add_party(db, name)
    db.execute("INSERT INTO party_alias (party_id, kind, value, source) VALUES (?, 'vpa', ?, 'auto')", (party, vpa))
    return vpa


@pytest.mark.parametrize("how", ["skip", "", "YES", "maybe"])
def test_only_yes_and_no_are_answers(db: sqlite3.Connection, how: str) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, MINE, OTHER)
    with pytest.raises(service.InvalidAnswer):
        service.answer_own_vpa(db, alias_of(db, MINE), how)
    assert offered(db) == [MINE, OTHER] and count(db, "review_label") == 0


def test_a_yes_that_cannot_be_saved_stores_no_answer(db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, MINE, OTHER)

    def refuse(*args: object, **kwargs: object) -> None:
        raise link_service.OwnedByOther("taken a moment ago")

    monkeypatch.setattr(link_service, "own_vpa", refuse)
    with pytest.raises(link_service.OwnedByOther):
        service.answer_own_vpa(db, alias_of(db, MINE), "yes")
    assert count(db, "review_label") == 0 and count(db, "link_save") == 0


def test_an_id_whose_payee_was_merged_is_still_offered_and_answered(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, MINE, OTHER)
    kept = add_party(db, "Test Shop Kept")
    party_service.merge(db, holder(db, MINE), kept)
    got = {o.vpa: o for o in service.own_vpa_offers(db)}
    assert got[MINE].payee_id == kept
    service.answer_own_vpa(db, got[MINE].alias_id, "yes")
    assert owners(db) == [(MINE, self_id(db))]


# --- API ---

def ok(r: Any, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def test_the_api_needs_a_session(anon: TestClient) -> None:
    assert anon.get("/api/transfers/own-upi-ids").status_code == 401
    assert anon.post("/api/transfers/own-upi-ids/answer", json={"alias_id": 1, "answer": "no"}).status_code == 401


def test_the_api_lists_the_offers_and_a_yes_returns_the_save_to_undo(client: TestClient, db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, MINE, OTHER)
    items = ok(client.get("/api/transfers/own-upi-ids"))["items"]
    assert [i["vpa"] for i in items] == [MINE, OTHER] and items[0]["transfers"] == 1
    assert {"alias_id", "vpa", "payee_id", "payee_name", "transfers", "last_date"} <= set(items[0])
    got = ok(client.post("/api/transfers/own-upi-ids/answer", json={"alias_id": items[0]["alias_id"], "answer": "yes"}))
    assert got["save_id"] and owners(db) == [(MINE, self_id(db))]
    ok(client.post(f"/api/people/links/{got['save_id']}/undo"))
    assert owners(db) == []


def test_the_api_keeps_a_no_and_refuses_it_a_second_time(client: TestClient, db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, MINE, OTHER)
    alias_id = alias_of(db, MINE)
    assert ok(client.post("/api/transfers/own-upi-ids/answer", json={"alias_id": alias_id, "answer": "no"}))["save_id"] is None
    r = client.post("/api/transfers/own-upi-ids/answer", json={"alias_id": alias_id, "answer": "yes"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "already_answered"
    assert [i["vpa"] for i in ok(client.get("/api/transfers/own-upi-ids"))["items"]] == [OTHER]


def test_the_api_refuses_an_id_that_is_not_offered_and_a_bad_answer(client: TestClient, db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, MINE, OTHER)
    r = client.post("/api/transfers/own-upi-ids/answer", json={"alias_id": 9_999, "answer": "yes"})
    assert r.status_code == 404 and r.json()["detail"]["code"] == "not_offered"
    r = client.post("/api/transfers/own-upi-ids/answer", json={"alias_id": alias_of(db, MINE), "answer": "skip"})
    assert r.status_code == 422
    assert count(db, "review_label") == 0 and owners(db) == []
