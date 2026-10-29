"""A person is a field of its own, next to the payee: setting it hides nothing and splits no series.
All data is invented."""

import sqlite3
from typing import Any

from fastapi.testclient import TestClient

from app.repo import transactions as repo
from app.services import counterparties
from app.services import people as people_service
from app.services import recurring as recurring_service
from app.services import transactions as service
from tests.repo.conftest import add_account, add_party, add_txn

PAT = "UPI-TEST PAT ONE-PAT.ONE@OKTEST-TEST0000001-612345678901-RENT"
PAT_AGAIN = "UPI-TEST PAT ONE-PAT.ONE@OKTEST-TEST0000001-612345678902-RENT"


def payee_rows(db: sqlite3.Connection, narrations: list[str], dates: list[str]) -> list[int]:
    """Rows resolved to one payee (made from the first narration's aliases)."""
    account = add_account(db)
    ids = [add_txn(db, account, "debit", 50_000, d, narration=n) for n, d in zip(narrations, dates)]
    counterparties.resolve_rows(db, _rows(db, ids))
    return ids


def _rows(db: sqlite3.Connection, ids: list[int]) -> list[repo.Transaction]:
    return [t for i in ids if (t := repo.get_transaction(db, i)) is not None]


def item(client: TestClient, tid: int) -> dict[str, Any]:
    return next(t for t in client.get("/api/transactions").json()["items"] if t["id"] == tid)


def test_a_row_shows_its_payee_and_its_person_apart(client: TestClient, db: sqlite3.Connection) -> None:
    (tid,) = payee_rows(db, [PAT], ["2026-01-05"])
    pat = add_party(db, "Test Pat", "person")
    payee = db.execute('SELECT party_id FROM "transaction" WHERE id = ?', (tid,)).fetchone()[0]
    assert (item(client, tid)["payee_id"], item(client, tid)["person_id"]) == (payee, None)
    r = client.patch(f"/api/transactions/{tid}", json={"person_id": pat})
    assert r.status_code == 200, r.text
    t = r.json()
    assert (t["payee_id"], t["payee_name"], t["person_id"], t["person_name"]) == (payee, "Test Pat One", pat, "Test Pat")


def test_setting_a_person_leaves_the_payee_alone(client: TestClient, db: sqlite3.Connection) -> None:
    (tid,) = payee_rows(db, [PAT], ["2026-01-05"])
    before = tuple(db.execute('SELECT party_id, party_source FROM "transaction" WHERE id = ?', (tid,)).fetchone())
    pat = add_party(db, "Test Pat", "person")
    client.patch(f"/api/transactions/{tid}", json={"person_id": pat})
    assert tuple(db.execute('SELECT party_id, party_source FROM "transaction" WHERE id = ?', (tid,)).fetchone()) == before
    assert tuple(db.execute('SELECT person_id, person_source FROM "transaction" WHERE id = ?', (tid,)).fetchone()) == (pat, "manual")


def test_choosing_nobody_is_kept_as_a_manual_empty_person_and_the_payee_stays(client: TestClient,
                                                                              db: sqlite3.Connection) -> None:
    (tid,) = payee_rows(db, [PAT], ["2026-01-05"])
    pat = add_party(db, "Test Pat", "person")
    client.patch(f"/api/transactions/{tid}", json={"person_id": pat})
    assert client.patch(f"/api/transactions/{tid}", json={"person_id": None}).status_code == 200
    assert tuple(db.execute('SELECT person_id, person_source FROM "transaction" WHERE id = ?', (tid,)).fetchone()) == (None, "manual")
    assert item(client, tid)["payee_name"] == "Test Pat One"


def test_a_person_chosen_for_one_row_does_not_split_a_series(db: sqlite3.Connection) -> None:
    ids = payee_rows(db, [PAT] * 4, ["2026-01-05", "2026-02-05", "2026-03-05", "2026-04-05"])
    pat = add_party(db, "Test Pat", "person")
    service.edit(db, ids[1], service.Edit(set_person=True, person_id=pat))
    recurring_service.run_detector(db)
    assert db.execute("SELECT count(*) FROM recurring_series").fetchone()[0] == 1
    assert [r[0] for r in db.execute("SELECT transaction_id FROM recurring_series_txn ORDER BY 1")] == ids


def test_a_new_row_of_a_payee_that_is_a_person_gets_that_person_as_a_link(db: sqlite3.Connection) -> None:
    account = add_account(db)
    pat = add_party(db, "Test Pat", "person")
    db.execute("INSERT INTO party_alias (party_id, kind, value, source) VALUES (?, 'vpa', 'pat.one@oktest', 'manual')", (pat,))
    first = add_txn(db, account, "debit", 50_000, "2026-01-05", narration=PAT)
    nobody = add_txn(db, account, "debit", 50_000, "2026-02-05", narration=PAT_AGAIN)
    db.execute('UPDATE "transaction" SET person_source = \'manual\' WHERE id = ?', (nobody,))
    counterparties.resolve_rows(db, _rows(db, [first, nobody]))
    got = {i: tuple(db.execute('SELECT party_id, person_id, person_source FROM "transaction" WHERE id = ?', (i,)).fetchone())
           for i in (first, nobody)}
    assert got[first] == (pat, pat, "link")
    assert got[nobody] == (pat, None, "manual")  # a choice of nobody is never replaced


def test_similar_rows_for_a_person_skip_the_rows_whose_person_was_chosen(client: TestClient,
                                                                       db: sqlite3.Connection) -> None:
    a, b, c = payee_rows(db, [PAT] * 3, ["2026-01-05", "2026-02-05", "2026-03-05"])
    pat = add_party(db, "Test Pat", "person")
    client.patch(f"/api/transactions/{b}", json={"person_id": pat})
    got = client.get(f"/api/transactions/{a}/similar", params={"for": "person"}).json()
    assert [t["id"] for t in got["items"]] == [c]
    assert client.post(f"/api/transactions/{a}/similar/apply", json={"person_id": pat, "transaction_ids": [c]}).json() == {"changed": 1}
    assert tuple(db.execute('SELECT party_source, person_id, person_source FROM "transaction" WHERE id = ?', (c,)).fetchone()) == ("auto", pat, "manual")


def test_the_people_list_counts_the_rows_given_to_each_person(client: TestClient, db: sqlite3.Connection) -> None:
    a, _ = payee_rows(db, [PAT] * 2, ["2026-01-05", "2026-02-05"])
    pat, _ = people_service.add(db, "Test Pat")
    client.patch(f"/api/transactions/{a}", json={"person_id": pat.id})
    assert [(p["name"], p["count"]) for p in client.get("/api/people").json()["items"]] == [("Test Pat", 1)]


def test_merging_a_person_into_another_moves_the_rows_given_to_it(client: TestClient, db: sqlite3.Connection) -> None:
    (tid,) = payee_rows(db, [PAT], ["2026-01-05"])
    old, _ = people_service.add(db, "Test Pat Old")
    new, _ = people_service.add(db, "Test Pat New")
    client.patch(f"/api/transactions/{tid}", json={"person_id": old.id})
    r = client.post(f"/api/parties/{old.id}/merge", json={"into": new.id})
    assert r.status_code == 200, r.text
    assert tuple(db.execute('SELECT person_id, person_source FROM "transaction" WHERE id = ?', (tid,)).fetchone()) == (new.id, "manual")
    assert item(client, tid)["person_name"] == "Test Pat New"

