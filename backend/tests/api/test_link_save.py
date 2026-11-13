"""POST /api/people/links and its undo: ticked rows get a person, their UPI IDs get an owner, one Undo takes back
exactly what one save set. All data is invented."""

import sqlite3
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.repo import transactions as repo
from app.services import counterparties
from app.services import recurring as recurring_service
from app.services import transfers as transfer_service
from tests.repo.conftest import add_account, add_party, add_txn

PAT = "UPI-TEST PAT ONE-PAT.ONE@OKTEST-TEST0000001-6123456789{:02d}-RENT"
SAM = "UPI-TEST SAM TWO-SAM.TWO@OKTEST-TEST0000002-6123456789{:02d}-RENT"
NO_ID = "NEFT TEST SENDER ONE"


def rows(db: sqlite3.Connection, template: str, n: int, account: int | None = None, first_month: int = 1) -> list[int]:
    """`n` monthly rows of one payee, resolved the way an import resolves them."""
    acc = account or add_account(db)
    ids = [add_txn(db, acc, "debit", 50_000, f"2026-{first_month + i:02d}-05", balance=1000 + i,
                   narration=template.format(i)) for i in range(n)]
    counterparties.resolve_rows(db, [t for i in ids if (t := repo.get_transaction(db, i)) is not None])
    return ids


def save(client: TestClient, person: int, ids: list[int], future: bool | None = None) -> Any:
    body: dict[str, Any] = {"person_id": person, "txn_ids": ids}
    if future is not None:
        body["link_future"] = future
    return client.post("/api/people/links", json=body)


def ok(r: Any, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def person_of(db: sqlite3.Connection, txn: int) -> tuple[int | None, str | None]:
    return tuple(db.execute('SELECT person_id, person_source FROM "transaction" WHERE id = ?', (txn,)).fetchone())


def owners(db: sqlite3.Connection) -> list[tuple[str, int]]:
    return [tuple(r) for r in db.execute(
        "SELECT a.value, o.owner_party_id FROM clue_owner o JOIN party_alias a ON a.id = o.alias_id ORDER BY a.value")]


def test_needs_a_session(anon: TestClient) -> None:
    assert anon.post("/api/people/links", json={"person_id": 1, "txn_ids": [1]}).status_code == 401
    assert anon.post("/api/people/links/1/undo").status_code == 401


def test_ticked_rows_get_the_person_a_hand_set_row_is_skipped_and_the_upi_id_gets_an_owner(
        client: TestClient, db: sqlite3.Connection) -> None:
    ids = rows(db, PAT, 10, first_month=1)
    pat, other = add_party(db, "Test Pat", "person"), add_party(db, "Test Other", "person")
    client.patch(f"/api/transactions/{ids[3]}", json={"person_id": other})
    got = ok(save(client, pat, ids))
    assert got["save_id"] and (got["linked"], got["skipped_hand_set"], got["owners_set"]) == (9, 1, 1)
    assert [person_of(db, i) for i in ids] == [(pat, "link")] * 3 + [(other, "manual")] + [(pat, "link")] * 6
    assert owners(db) == [("pat.one@oktest", pat)]


def test_a_save_changes_no_payee(client: TestClient, db: sqlite3.Connection) -> None:
    ids = rows(db, PAT, 3)
    before = db.execute('SELECT id, party_id, party_source FROM "transaction" ORDER BY id').fetchall()
    ok(save(client, add_party(db, "Test Pat", "person"), ids))
    assert db.execute('SELECT id, party_id, party_source FROM "transaction" ORDER BY id').fetchall() == before


def test_undo_clears_exactly_what_that_save_set(client: TestClient, db: sqlite3.Connection) -> None:
    ids = rows(db, PAT, 10)
    pat, other = add_party(db, "Test Pat", "person"), add_party(db, "Test Other", "person")
    client.patch(f"/api/transactions/{ids[3]}", json={"person_id": other})
    s = ok(save(client, pat, ids))["save_id"]
    undone = ok(client.post(f"/api/people/links/{s}/undo"))
    assert (undone["restored"], undone["kept"], undone["owners_removed"]) == (9, 0, 1)
    assert [person_of(db, i) for i in ids] == [(None, None)] * 3 + [(other, "manual")] + [(None, None)] * 6
    assert owners(db) == []
    assert db.execute("SELECT undone_at IS NOT NULL FROM link_save WHERE id = ?", (s,)).fetchone()[0] == 1


def test_a_row_changed_by_hand_after_the_save_stays_when_it_is_undone(client: TestClient, db: sqlite3.Connection) -> None:
    ids = rows(db, PAT, 4)
    pat, other = add_party(db, "Test Pat", "person"), add_party(db, "Test Other", "person")
    s = ok(save(client, pat, ids))["save_id"]
    client.patch(f"/api/transactions/{ids[1]}", json={"person_id": other})
    undone = ok(client.post(f"/api/people/links/{s}/undo"))
    assert (undone["restored"], undone["kept"]) == (3, 1)
    assert person_of(db, ids[1]) == (other, "manual")
    assert person_of(db, ids[0]) == (None, None)


def test_a_save_replaces_an_earlier_link_and_undo_puts_it_back(client: TestClient, db: sqlite3.Connection) -> None:
    ids = rows(db, NO_ID + " {:02d}", 3)
    a, b = add_party(db, "Test Person A", "person"), add_party(db, "Test Person B", "person")
    s1 = ok(save(client, a, ids))["save_id"]
    s2 = ok(save(client, b, ids[:2]))["save_id"]
    assert [person_of(db, i) for i in ids] == [(b, "link"), (b, "link"), (a, "link")]
    ok(client.post(f"/api/people/links/{s2}/undo"))
    assert [person_of(db, i) for i in ids] == [(a, "link")] * 3
    assert s1 != s2


def test_undoing_an_older_save_leaves_a_row_a_later_save_changed(client: TestClient, db: sqlite3.Connection) -> None:
    ids = rows(db, NO_ID + " {:02d}", 2)
    a, b = add_party(db, "Test Person A", "person"), add_party(db, "Test Person B", "person")
    s1 = ok(save(client, a, ids))["save_id"]
    s2 = ok(save(client, b, ids[:1]))["save_id"]
    undone = ok(client.post(f"/api/people/links/{s1}/undo"))
    assert (undone["restored"], undone["kept"]) == (1, 1)
    assert [person_of(db, i) for i in ids] == [(b, "link"), (None, None)]
    ok(client.post(f"/api/people/links/{s2}/undo"))
    assert [person_of(db, i) for i in ids] == [(None, None), (None, None)]  # the undone link does not come back


def test_names_and_account_numbers_never_get_an_owner(client: TestClient, db: sqlite3.Connection) -> None:
    ids = rows(db, NO_ID + " {:02d}", 2)
    got = ok(save(client, add_party(db, "Test Pat", "person"), ids))
    assert (got["linked"], got["owners_set"]) == (2, 0)
    assert owners(db) == []


def test_leaving_rows_of_the_upi_id_unticked_warns_and_writes_nothing(client: TestClient, db: sqlite3.Connection) -> None:
    ids = rows(db, PAT, 12) + rows(db, PAT, 8, first_month=1)
    pat = add_party(db, "Test Pat", "person")
    r = save(client, pat, ids[:18])
    assert r.status_code == 409
    assert (r.json()["detail"]["code"], r.json()["detail"]["count"]) == ("unticked_rows", 2)
    assert [person_of(db, i) for i in ids] == [(None, None)] * 20
    assert owners(db) == [] and db.execute("SELECT count(*) FROM link_save").fetchone()[0] == 0


def test_answering_yes_links_the_rows_and_owns_the_upi_id(client: TestClient, db: sqlite3.Connection) -> None:
    ids = rows(db, PAT, 5)
    pat = add_party(db, "Test Pat", "person")
    got = ok(save(client, pat, ids[:3], future=True))
    assert (got["linked"], got["owners_set"]) == (3, 1)
    assert owners(db) == [("pat.one@oktest", pat)]


def test_answering_no_links_the_rows_and_owns_nothing(client: TestClient, db: sqlite3.Connection) -> None:
    ids = rows(db, PAT, 5)
    pat = add_party(db, "Test Pat", "person")
    got = ok(save(client, pat, ids[:3], future=False))
    assert (got["linked"], got["owners_set"]) == (3, 0)
    assert owners(db) == []


def test_unticked_rows_that_are_hand_set_or_already_the_persons_do_not_warn(client: TestClient,
                                                                         db: sqlite3.Connection) -> None:
    ids = rows(db, PAT, 4)
    pat, other = add_party(db, "Test Pat", "person"), add_party(db, "Test Other", "person")
    client.patch(f"/api/transactions/{ids[0]}", json={"person_id": other})
    client.patch(f"/api/transactions/{ids[1]}", json={"person_id": None})
    db.execute('UPDATE "transaction" SET person_id = ?, person_source = \'link\' WHERE id = ?', (pat, ids[2]))
    assert ok(save(client, pat, ids[3:]))["owners_set"] == 1


def test_a_save_for_another_person_takes_over_the_upi_id_and_undo_gives_it_back(client: TestClient,
                                                                               db: sqlite3.Connection) -> None:
    first, second = rows(db, PAT, 2)
    a, b = add_party(db, "Test Person A", "person"), add_party(db, "Test Person B", "person")
    ok(save(client, a, [first, second]))
    got = ok(save(client, b, [first]))
    assert (got["linked"], got["owners_set"]) == (1, 1)
    assert owners(db) == [("pat.one@oktest", b)]
    assert [person_of(db, i) for i in (first, second)] == [(b, "link"), (a, "link")]
    undone = ok(client.post(f"/api/people/links/{got['save_id']}/undo"))
    assert (undone["restored"], undone["owners_removed"]) == (1, 1)
    assert owners(db) == [("pat.one@oktest", a)]
    assert person_of(db, first) == (a, "link")


def test_undoing_the_takeovers_in_any_order_leaves_the_right_owner(client: TestClient, db: sqlite3.Connection) -> None:
    rows(db, PAT, 3)
    ids = [r[0] for r in db.execute('SELECT id FROM "transaction" ORDER BY id')]
    a, b, c = (add_party(db, f"Test Person {n}", "person") for n in "ABC")
    s1 = ok(save(client, a, ids))["save_id"]
    s2 = ok(save(client, b, ids[:2]))["save_id"]
    s3 = ok(save(client, c, ids[:1]))["save_id"]
    assert owners(db) == [("pat.one@oktest", c)]
    ok(client.post(f"/api/people/links/{s2}/undo"))
    assert owners(db) == [("pat.one@oktest", c)]  # the newer takeover still holds it
    ok(client.post(f"/api/people/links/{s3}/undo"))
    assert owners(db) == [("pat.one@oktest", a)]  # the undone one is skipped, not brought back
    ok(client.post(f"/api/people/links/{s1}/undo"))
    assert owners(db) == []


def test_undoing_the_first_save_while_a_takeover_holds_the_id_leaves_it_with_the_taker(client: TestClient,
                                                                                    db: sqlite3.Connection) -> None:
    ids = rows(db, PAT, 2)
    a, b = add_party(db, "Test Person A", "person"), add_party(db, "Test Person B", "person")
    s1 = ok(save(client, a, ids))["save_id"]
    s2 = ok(save(client, b, ids))["save_id"]
    ok(client.post(f"/api/people/links/{s1}/undo"))
    assert owners(db) == [("pat.one@oktest", b)]
    ok(client.post(f"/api/people/links/{s2}/undo"))
    assert owners(db) == []  # the first person's ownership was undone, so it does not come back
    assert db.execute("SELECT count(*) FROM clue_owner_prev").fetchone()[0] == 0


def test_answering_no_to_the_warning_leaves_the_owner_with_the_first_person(client: TestClient,
                                                                         db: sqlite3.Connection) -> None:
    first, second, third = rows(db, PAT, 3)
    a, b = add_party(db, "Test Person A", "person"), add_party(db, "Test Person B", "person")
    ok(save(client, a, [first, second, third]))
    db.execute('UPDATE "transaction" SET person_id = NULL, person_source = NULL WHERE id = ?', (third,))
    got = ok(save(client, b, [first], future=False))
    assert (got["linked"], got["owners_set"]) == (1, 0)
    assert owners(db) == [("pat.one@oktest", a)]


def test_a_upi_id_that_is_yours_is_not_taken_by_a_person(client: TestClient, db: sqlite3.Connection) -> None:
    ids = rows(db, PAT, 2)
    ok(client.post("/api/people/mine", json={"payee_id": db.execute(
        'SELECT party_id FROM "transaction" WHERE id = ?', (ids[0],)).fetchone()[0]}))
    pat = add_party(db, "Test Pat", "person")
    db.execute('UPDATE "transaction" SET person_id = NULL, person_source = NULL WHERE id = ?', (ids[0],))
    r = save(client, pat, [ids[0]])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "owned_by_other"
    assert "yours" in r.json()["detail"]["message"]
    assert owners(db) == [("pat.one@oktest", db.execute("SELECT id FROM party WHERE kind = 'self'").fetchone()[0])]


def test_a_save_that_changes_nothing_leaves_no_entry(client: TestClient, db: sqlite3.Connection) -> None:
    ids = rows(db, PAT, 2)
    pat = add_party(db, "Test Pat", "person")
    ok(save(client, pat, ids))
    again = ok(save(client, pat, ids))
    assert (again["save_id"], again["linked"], again["already"], again["owners_set"]) == (None, 0, 2, 0)
    assert db.execute("SELECT count(*) FROM link_save").fetchone()[0] == 1


def test_undoing_a_save_that_set_no_owner_keeps_the_owner_an_earlier_save_set(client: TestClient,
                                                                              db: sqlite3.Connection) -> None:
    ids = rows(db, PAT, 4)
    pat = add_party(db, "Test Pat", "person")
    ok(save(client, pat, ids[:2], future=True))
    s2 = ok(save(client, pat, ids[2:]))
    assert s2["owners_set"] == 0
    ok(client.post(f"/api/people/links/{s2['save_id']}/undo"))
    assert owners(db) == [("pat.one@oktest", pat)]


def test_a_second_undo_and_an_unknown_save_are_refused(client: TestClient, db: sqlite3.Connection) -> None:
    s = ok(save(client, add_party(db, "Test Pat", "person"), rows(db, PAT, 1)))["save_id"]
    ok(client.post(f"/api/people/links/{s}/undo"))
    again = client.post(f"/api/people/links/{s}/undo")
    assert again.status_code == 409 and again.json()["detail"]["code"] == "already_undone"
    gone = client.post(f"/api/people/links/{s + 99}/undo")
    assert gone.status_code == 404 and gone.json()["detail"]["code"] == "unknown_save"


def test_the_person_must_be_a_person_and_the_rows_must_exist(client: TestClient, db: sqlite3.Connection) -> None:
    ids = rows(db, PAT, 2)
    shop = add_party(db, "Test Shop", "merchant")
    r = save(client, shop, ids)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "unknown_person"
    pat = add_party(db, "Test Pat", "person")
    r = save(client, pat, [*ids, 99999])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "unknown_rows"
    assert save(client, pat, []).status_code == 422
    assert [person_of(db, i) for i in ids] == [(None, None)] * 2


def test_a_link_changes_no_recurring_series_and_no_transfer_suggestion(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    ids = rows(db, PAT, 4, acc)
    pat = add_party(db, "Test Pat", "person")

    def state() -> tuple[list[Any], list[Any], list[Any]]:
        recurring_service.run_detector(db)
        transfer_service.run_matcher(db)
        return (db.execute("SELECT * FROM recurring_series ORDER BY id").fetchall(),
                db.execute("SELECT * FROM recurring_series_txn ORDER BY 1, 2").fetchall(),
                db.execute("SELECT * FROM transfer_link ORDER BY id").fetchall())

    before = state()
    assert before[0]
    ok(save(client, pat, ids))
    assert state() == before


def _owning(db: sqlite3.Connection, count: int) -> tuple[int, list[int]]:
    acc = add_account(db)
    ids: list[int] = []
    for k in range(count):
        ids += rows(db, f"UPI-TEST PAYEE {k}-PAYEE{k}.X@OKTEST-TEST0000003-6123456789{{:02d}}-RENT", 2, account=acc,
                    first_month=1 + 2 * (k % 5))
    return add_party(db, "Test Pat", "person"), ids


def _scans(db: sqlite3.Connection, person: int, ids: list[int]) -> tuple[int, int]:
    from app.services import links
    scans: list[str] = []
    db.set_trace_callback(lambda sql: scans.append(sql) if "narration" in sql and "LIKE" in sql.upper() else None)
    try:
        saved = links.save(db, person, ids)
    finally:
        db.set_trace_callback(None)
    return saved.owners_set, len(scans)


def test_a_save_that_owns_many_upi_ids_reads_the_narrations_once(db: sqlite3.Connection) -> None:
    from app.services import links
    person, ids = _owning(db, links._FEW_IDS + 5)
    owned, scans = _scans(db, person, ids)
    assert owned == links._FEW_IDS + 5 and scans == 1


def test_a_save_that_owns_a_few_upi_ids_looks_each_up_on_its_own(db: sqlite3.Connection) -> None:
    person, ids = _owning(db, 3)
    assert _scans(db, person, ids) == (3, 3)


def test_the_unticked_count_is_the_same_with_many_upi_ids(client: TestClient, db: sqlite3.Connection,
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import links
    monkeypatch.setattr(links, "_FEW_IDS", 0)  # the one-pass count, here for two IDs
    pat_ids = rows(db, PAT, 4)
    sam_ids = rows(db, SAM, 4, first_month=5)
    person = add_party(db, "Test Pat", "person")
    r = save(client, person, pat_ids[:2] + sam_ids[:3])
    assert r.status_code == 409
    assert (r.json()["detail"]["code"], r.json()["detail"]["count"]) == ("unticked_rows", 3)  # 2 of Pat's, 1 of Sam's
