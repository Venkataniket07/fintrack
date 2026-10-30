"""Undo of a merge: what is still where the merge put it goes back, what changed since stays and is listed, and a merge
undone gives the database it had apart from the log. All data is invented."""

import sqlite3
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.repo import links as links_repo
from app.repo import parties
from tests.api.test_link_save import save
from tests.api.test_mark_mine import PAT, SAM, owners, person_of, rows
from tests.api.test_parties_api import give, ok, refused, series
from tests.repo.conftest import add_account, add_party, count

SNAPSHOT = {
    "party": "SELECT * FROM party ORDER BY id",
    "alias": "SELECT * FROM party_alias ORDER BY id",
    "txn": 'SELECT id, party_id, party_source, person_id, person_source FROM "transaction" ORDER BY id',
    "owner": "SELECT * FROM clue_owner ORDER BY id",
    "owner_prev": "SELECT * FROM clue_owner_prev ORDER BY id",
    "series": "SELECT id, party_id FROM recurring_series ORDER BY id",
    "save": "SELECT * FROM link_save ORDER BY id",
    "save_row": "SELECT * FROM link_save_row ORDER BY save_id, txn_id",
}


def snapshot(db: sqlite3.Connection) -> dict[str, list[tuple[Any, ...]]]:
    return {name: [tuple(r) for r in db.execute(sql)] for name, sql in SNAPSHOT.items()}


def merge(client: TestClient, src: int, dst: int) -> int:
    return int(ok(client.post(f"/api/parties/{src}/merge", json={"into": dst}))["merge_id"])


def undo(client: TestClient, merge_id: int) -> Any:
    return ok(client.post(f"/api/parties/merges/{merge_id}/undo"))


def test_merge_then_undo_gives_back_the_database_it_had(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    shop_a, shop_b = add_party(db, "Test Shop One"), add_party(db, "Test Shop Two")
    give(db, acc, shop_a, 1)
    give(db, acc, shop_a, 2, source="manual")
    give(db, acc, shop_b, 3)
    parties.add_alias(db, shop_a, "name", "Test Shop One", "auto")
    parties.add_alias(db, shop_b, "name", "Test Shop Two", "auto")
    series(db, acc, shop_a)
    pat, sam = add_party(db, "Pat One", "person"), add_party(db, "Sam Two", "person")
    ids = rows(db, PAT, 3) + rows(db, SAM, 2, first_month=5)
    ok(save(client, pat, ids[:3]))
    ok(save(client, sam, ids[3:]))
    before = snapshot(db)

    first, second = merge(client, shop_a, shop_b), merge(client, pat, sam)
    assert snapshot(db) != before
    undone = undo(client, second)
    assert undone["source_id"] == pat and undone["kept"] == [] and undone["restored"] > 0
    undo(client, first)

    assert snapshot(db) == before
    assert db.execute("SELECT count(*) FROM party_merge WHERE undone_at IS NULL").fetchone()[0] == 0
    assert count(db, "party_merge") == 2


def test_the_source_is_in_the_lists_again(client: TestClient, db: sqlite3.Connection) -> None:
    src, dst = add_party(db, "Pat One", "person"), add_party(db, "Pat Won", "person")
    m = merge(client, src, dst)
    assert [p["id"] for p in ok(client.get("/api/people"))["items"]] == [dst]
    undo(client, m)
    assert [p["id"] for p in ok(client.get("/api/people"))["items"]] == [src, dst]
    assert parties.get_party(db, src) is not None


def test_a_row_given_to_someone_else_since_stays_and_is_listed(client: TestClient, db: sqlite3.Connection) -> None:
    pat, sam, kim = (add_party(db, n, "person") for n in ("Pat One", "Sam Two", "Kim Three"))
    ids = rows(db, PAT, 3)
    ok(save(client, pat, ids))
    m = merge(client, pat, sam)
    db.execute('UPDATE "transaction" SET person_id = ?, person_source = \'manual\' WHERE id = ?', (kim, ids[1]))

    got = undo(client, m)

    assert got["kept"] == [{"kind": "person_row", "ref_id": ids[1]}]
    assert [person_of(db, i) for i in ids] == [(pat, "link"), (kim, "manual"), (pat, "link")]


def test_a_upi_id_taken_over_since_stays_and_is_listed(client: TestClient, db: sqlite3.Connection) -> None:
    pat, sam, kim = (add_party(db, n, "person") for n in ("Pat One", "Sam Two", "Kim Three"))
    ids = rows(db, PAT, 2)
    ok(save(client, pat, ids))
    m = merge(client, pat, sam)
    alias = parties.find_alias(db, "vpa", "pat.one@oktest")
    assert alias is not None
    ok(save(client, kim, ids))  # takes the ID from sam, who now holds it
    assert links_repo.owner_of(db, alias.id) == kim

    got = undo(client, m)

    assert {"kind": "owner", "ref_id": alias.id} in got["kept"]
    assert links_repo.owner_of(db, alias.id) == kim


def test_what_arrived_on_the_target_after_the_merge_stays_there(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src, dst = add_party(db, "Test Shop One"), add_party(db, "Test Shop Two")
    old = give(db, acc, src, 1)
    m = merge(client, src, dst)
    new = give(db, acc, dst, 2)
    later = parties.add_alias(db, dst, "name", "Test Shop Two", "auto")
    later_series = series(db, acc, dst, 70000)

    got = undo(client, m)

    assert got["kept"] == []
    assert db.execute('SELECT party_id FROM "transaction" WHERE id IN (?, ?) ORDER BY id', (old, new)).fetchall() == [
        (src,), (dst,)]
    assert parties.list_aliases(db, dst) == [later]
    assert db.execute("SELECT party_id FROM recurring_series WHERE id = ?", (later_series,)).fetchone()[0] == dst


def test_a_row_that_is_gone_is_left_out_without_a_fuss(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src, dst = add_party(db, "Test Shop One"), add_party(db, "Test Shop Two")
    gone, kept = give(db, acc, src, 1), give(db, acc, src, 2)
    m = merge(client, src, dst)
    db.execute('DELETE FROM "transaction" WHERE id = ?', (gone,))
    assert undo(client, m)["kept"] == []
    assert db.execute('SELECT party_id FROM "transaction" WHERE id = ?', (kept,)).fetchone()[0] == src


def test_a_merge_is_undone_once(client: TestClient, db: sqlite3.Connection) -> None:
    src, dst = add_party(db, "Test Shop One"), add_party(db, "Test Shop Two")
    m = merge(client, src, dst)
    undo(client, m)
    refused(client.post(f"/api/parties/merges/{m}/undo"), 409, "merge_undone")
    refused(client.post(f"/api/parties/merges/{m + 99}/undo"), 404, "unknown_merge")


def test_the_later_merge_goes_first(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    a, b, c = (add_party(db, n) for n in ("Test Shop One", "Test Shop Two", "Test Shop Three"))
    t = give(db, acc, a, 1)
    first, second = merge(client, a, b), merge(client, b, c)
    refused(client.post(f"/api/parties/merges/{first}/undo"), 409, "later_merge")
    assert (parties.resolve(db, a), parties.get_party(db, a)) == (c, None)
    undo(client, second)
    undo(client, first)
    assert db.execute('SELECT party_id FROM "transaction" WHERE id = ?', (t,)).fetchone()[0] == a
    assert [parties.get_party(db, x) is not None for x in (a, b, c)] == [True] * 3


def test_a_person_cannot_come_back_under_a_name_another_person_has_taken(
        client: TestClient, db: sqlite3.Connection) -> None:
    pat, sam = add_party(db, "Pat One", "person"), add_party(db, "Sam Two", "person")
    m = merge(client, pat, sam)
    add_party(db, "pat one", "person")
    before = snapshot(db)
    refused(client.post(f"/api/parties/merges/{m}/undo"), 409, "name_taken")
    assert snapshot(db) == before


def test_a_payee_can_be_merged_again_after_an_undo(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src, dst = add_party(db, "Test Shop One"), add_party(db, "Test Shop Two")
    t = give(db, acc, src, 1)
    undo(client, merge(client, src, dst))
    again = merge(client, src, dst)
    assert db.execute("SELECT count(*) FROM party_merge_item WHERE merge_id = ?", (again,)).fetchone()[0] == 1
    assert db.execute('SELECT party_id FROM "transaction" WHERE id = ?', (t,)).fetchone()[0] == dst


def test_a_link_saved_for_a_person_is_undone_after_their_merge_was_undone(
        client: TestClient, db: sqlite3.Connection) -> None:
    pat, sam = add_party(db, "Pat One", "person"), add_party(db, "Sam Two", "person")
    ids = rows(db, PAT, 2)
    s = ok(save(client, pat, ids))["save_id"]
    undo(client, merge(client, pat, sam))
    undone = ok(client.post(f"/api/people/links/{s}/undo"))
    assert (undone["restored"], undone["kept"]) == (2, 0)
    assert [person_of(db, i) for i in ids] == [(None, None)] * 2
    assert owners(db) == []


def test_a_failure_part_way_through_an_undo_leaves_the_merge_in_place(
        client: TestClient, db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    acc = add_account(db)
    src, dst = add_party(db, "Test Shop One"), add_party(db, "Test Shop Two")
    give(db, acc, src, 1)
    m = merge(client, src, dst)
    after = snapshot(db)

    def boom(*_: object) -> None:
        raise RuntimeError("disk full")

    monkeypatch.setattr(parties, "finish_merge", boom)
    with pytest.raises(RuntimeError):
        client.post(f"/api/parties/merges/{m}/undo")
    assert snapshot(db) == after
    assert db.execute("SELECT undone_at FROM party_merge WHERE id = ?", (m,)).fetchone()[0] is None


def test_needs_a_session(anon: TestClient) -> None:
    assert anon.post("/api/parties/merges/1/undo").status_code == 401
