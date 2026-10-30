"""POST /api/people/mine: a payee marked as yours leaves the payee list, you own its UPI IDs, its rows show "You", and
nothing in the totals or the recurring series moves. The undo is the link undo. All data is invented."""

import sqlite3
from typing import Any

from fastapi.testclient import TestClient

from app.repo import transactions as repo
from app.services import counterparties
from app.services import recurring as recurring_service
from app.services import transfers as transfer_service
from tests.repo.conftest import add_account, add_party, add_txn, self_id

PAT = "UPI-TEST PAT ONE-PAT.ONE@OKTEST-TEST0000001-6123456789{:02d}-RENT"
PAT_SECOND = "UPI-TEST PAT ONE-PAT.TWO@OKTEST-TEST0000001-6123456790{:02d}-RENT"
SAM = "UPI-TEST SAM TWO-SAM.TWO@OKTEST-TEST0000002-6123456789{:02d}-RENT"


def rows(db: sqlite3.Connection, template: str, n: int, account: int | None = None, first_month: int = 1) -> list[int]:
    """`n` monthly rows resolved the way an import resolves them."""
    acc = account or add_account(db)
    ids = [add_txn(db, acc, "debit", 50_000, f"2026-{first_month + i:02d}-05", balance=1000 + i,
                   narration=template.format(i)) for i in range(n)]
    counterparties.resolve_rows(db, [t for i in ids if (t := repo.get_transaction(db, i)) is not None])
    return ids


def payee_of(db: sqlite3.Connection, txn: int) -> int:
    return int(db.execute('SELECT party_id FROM "transaction" WHERE id = ?', (txn,)).fetchone()[0])


def person_of(db: sqlite3.Connection, txn: int) -> tuple[int | None, str | None]:
    return tuple(db.execute('SELECT person_id, person_source FROM "transaction" WHERE id = ?', (txn,)).fetchone())


def mine(client: TestClient, payee: int) -> Any:
    return client.post("/api/people/mine", json={"payee_id": payee})


def ok(r: Any, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def listed(client: TestClient) -> list[int]:
    return [p["id"] for p in client.get("/api/parties").json()["items"]]


def owners(db: sqlite3.Connection) -> list[tuple[str, int]]:
    return [tuple(r) for r in db.execute(
        "SELECT a.value, o.owner_party_id FROM clue_owner o JOIN party_alias a ON a.id = o.alias_id ORDER BY a.value")]


def test_needs_a_session(anon: TestClient) -> None:
    assert anon.post("/api/people/mine", json={"payee_id": 1}).status_code == 401


def test_the_payee_leaves_the_list_and_its_upi_ids_are_yours(client: TestClient, db: sqlite3.Connection) -> None:
    ids = rows(db, PAT, 3) + rows(db, SAM, 2)
    pat, sam = payee_of(db, ids[0]), payee_of(db, ids[3])
    assert {pat, sam} <= set(listed(client))
    got = ok(mine(client, pat))
    assert got["save_id"] and (got["linked"], got["skipped_hand_set"], got["owners_set"]) == (3, 0, 1)
    assert pat not in listed(client) and sam in listed(client)
    assert owners(db) == [("pat.one@oktest", self_id(db))]


def test_every_upi_id_of_the_payee_is_owned(client: TestClient, db: sqlite3.Connection) -> None:
    first = rows(db, PAT, 2)
    second = rows(db, PAT_SECOND, 2)
    pat = payee_of(db, first[0])
    db.execute("UPDATE party_alias SET party_id = ? WHERE party_id = ?", (pat, payee_of(db, second[0])))
    db.execute('UPDATE "transaction" SET party_id = ? WHERE id IN (?, ?)', (pat, *second))
    assert ok(mine(client, pat))["owners_set"] == 2
    assert [o for _, o in owners(db)] == [self_id(db)] * 2


def test_its_rows_show_you_and_keep_their_payee(client: TestClient, db: sqlite3.Connection) -> None:
    ids = rows(db, PAT, 3)
    pat = payee_of(db, ids[0])
    ok(mine(client, pat))
    assert [person_of(db, i) for i in ids] == [(self_id(db), "link")] * 3
    assert {payee_of(db, i) for i in ids} == {pat}
    items = client.get("/api/transactions").json()["items"]
    assert {(t["person_name"], t["description"]) for t in items if t["id"] in ids} == {("You", "You")}


def test_a_row_you_set_by_hand_is_skipped(client: TestClient, db: sqlite3.Connection) -> None:
    ids = rows(db, PAT, 3)
    other = add_party(db, "Test Other", "person")
    client.patch(f"/api/transactions/{ids[1]}", json={"person_id": other})
    got = ok(mine(client, payee_of(db, ids[0])))
    assert (got["linked"], got["skipped_hand_set"]) == (2, 1)
    assert person_of(db, ids[1]) == (other, "manual")


def test_an_earlier_link_to_a_person_is_replaced_and_undo_puts_it_back(client: TestClient, db: sqlite3.Connection) -> None:
    ids = rows(db, PAT, 2)
    pat = add_party(db, "Test Pat", "person")
    db.execute('UPDATE "transaction" SET person_id = ?, person_source = \'link\' WHERE id = ?', (pat, ids[0]))
    s = ok(mine(client, payee_of(db, ids[0])))["save_id"]
    assert person_of(db, ids[0]) == (self_id(db), "link")
    ok(client.post(f"/api/people/links/{s}/undo"))
    assert [person_of(db, i) for i in ids] == [(pat, "link"), (None, None)]


def test_totals_and_the_series_count_do_not_move(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    ids = rows(db, PAT, 4, acc)

    def state() -> tuple[Any, ...]:
        recurring_service.run_detector(db)
        transfer_service.run_matcher(db)
        summary = client.get("/api/reports/summary", params={"date_from": "2026-01-01", "date_to": "2026-12-31"}).json()
        return (summary["income"], summary["expense"], summary["investment"], summary["excluded"], summary["pending"],
                db.execute("SELECT * FROM recurring_series ORDER BY id").fetchall(),
                db.execute("SELECT * FROM recurring_series_txn ORDER BY 1, 2").fetchall(),
                db.execute("SELECT * FROM transfer_link ORDER BY id").fetchall())

    before = state()
    assert before[5] and before[1]["total_paise"] == 200_000
    ok(mine(client, payee_of(db, ids[0])))
    assert state() == before


def test_undo_brings_the_payee_back_and_clears_exactly_what_the_mark_set(client: TestClient, db: sqlite3.Connection) -> None:
    ids = rows(db, PAT, 3)
    pat = payee_of(db, ids[0])
    other = add_party(db, "Test Other", "person")
    client.patch(f"/api/transactions/{ids[0]}", json={"person_id": other})
    s = ok(mine(client, pat))["save_id"]
    undone = ok(client.post(f"/api/people/links/{s}/undo"))
    assert (undone["restored"], undone["kept"], undone["owners_removed"]) == (2, 0, 1)
    assert pat in listed(client) and owners(db) == []
    assert [person_of(db, i) for i in ids] == [(other, "manual"), (None, None), (None, None)]


def test_a_payee_already_marked_is_refused_until_the_mark_is_undone(client: TestClient, db: sqlite3.Connection) -> None:
    pat = payee_of(db, rows(db, PAT, 2)[0])
    s = ok(mine(client, pat))["save_id"]
    again = mine(client, pat)
    assert again.status_code == 409 and again.json()["detail"]["code"] == "already_yours"
    assert db.execute("SELECT count(*) FROM link_save").fetchone()[0] == 1
    ok(client.post(f"/api/people/links/{s}/undo"))
    assert ok(mine(client, pat))["save_id"] != s


def test_a_upi_id_that_belongs_to_a_person_refuses_and_writes_nothing(client: TestClient, db: sqlite3.Connection) -> None:
    ids = rows(db, PAT, 2)
    pat = add_party(db, "Test Pat", "person")
    ok(client.post("/api/people/links", json={"person_id": pat, "txn_ids": ids}))
    r = mine(client, payee_of(db, ids[0]))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "owned_by_other"
    assert "Test Pat" in r.json()["detail"]["message"]
    assert db.execute("SELECT count(*) FROM link_save WHERE kind = 'mine'").fetchone()[0] == 0
    assert [person_of(db, i) for i in ids] == [(pat, "link")] * 2


def test_a_payee_that_has_no_upi_id_can_still_be_marked(client: TestClient, db: sqlite3.Connection) -> None:
    ids = rows(db, "NEFT TEST SENDER ONE {:02d}", 2)
    pat = payee_of(db, ids[0])
    got = ok(mine(client, pat))
    assert (got["linked"], got["owners_set"]) == (2, 0)
    assert pat not in listed(client)


def test_only_a_payee_can_be_marked(client: TestClient, db: sqlite3.Connection) -> None:
    person = add_party(db, "Test Pat", "person")
    for party in (self_id(db), person):
        r = mine(client, party)
        assert r.status_code == 400 and r.json()["detail"]["code"] == "not_a_payee"
    gone = mine(client, 99999)
    assert gone.status_code == 404 and gone.json()["detail"]["code"] == "unknown_payee"
    assert db.execute("SELECT count(*) FROM link_save").fetchone()[0] == 0


def test_a_rename_of_a_marked_payee_still_works(client: TestClient, db: sqlite3.Connection) -> None:
    pat = payee_of(db, rows(db, PAT, 1)[0])
    ok(mine(client, pat))
    assert client.patch(f"/api/parties/{pat}", json={"name": "Test Renamed"}).status_code == 200


def test_only_a_marked_payee_reads_you(client: TestClient, db: sqlite3.Connection) -> None:
    ids = rows(db, PAT, 1) + rows(db, SAM, 1)
    db.execute('UPDATE "transaction" SET party_id = ? WHERE id = ?', (self_id(db), ids[1]))
    ok(mine(client, payee_of(db, ids[0])))
    items = {t["id"]: t for t in client.get("/api/transactions").json()["items"]}
    assert items[ids[0]]["person_name"] == "You"
    assert items[ids[1]]["payee_name"] == db.execute("SELECT name FROM party WHERE kind = 'self'").fetchone()[0]
    assert items[ids[1]]["payee_name"] != "You" and items[ids[1]]["person_name"] is None


def test_a_marked_payee_is_not_merged_in_either_direction(client: TestClient, db: sqlite3.Connection) -> None:
    pat, sam = payee_of(db, rows(db, PAT, 1)[0]), payee_of(db, rows(db, SAM, 1)[0])
    s = ok(mine(client, pat))["save_id"]
    for source, target in ((pat, sam), (sam, pat)):
        r = client.post(f"/api/parties/{source}/merge", json={"into": target})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "marked_as_yours", r.text
    assert {pat, sam} <= {p for (p,) in db.execute("SELECT id FROM party")}
    ok(client.post(f"/api/people/links/{s}/undo"))
    assert client.post(f"/api/parties/{pat}/merge", json={"into": sam}).status_code == 200
