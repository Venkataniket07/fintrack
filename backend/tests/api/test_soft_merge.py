"""A merge keeps the source, hidden, and records what it moved so it can be undone later; every list and lookup of
people and payees skips a merged one. All data is invented."""

import inspect
import sqlite3
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import narration
from app.repo import links as links_repo
from app.repo import measure, parties
from app.services import people
from app.services.people import UnknownPayee, UnknownPerson
from tests.api.test_link_save import save
from tests.api.test_mark_mine import PAT, SAM, owners, person_of, rows
from tests.api.test_parties_api import give, ok, refused, series
from tests.repo.conftest import add_account, add_party, count


def merge(client: TestClient, src: int, dst: int) -> Any:
    return ok(client.post(f"/api/parties/{src}/merge", json={"into": dst}))


def items(db: sqlite3.Connection) -> set[tuple[str, int]]:
    return {(r[0], r[1]) for r in db.execute("SELECT kind, ref_id FROM party_merge_item")}


def pointer(db: sqlite3.Connection, party: int) -> int | None:
    return db.execute("SELECT merged_into_id FROM party WHERE id = ?", (party,)).fetchone()[0]


def test_the_source_is_kept_and_points_at_the_target(client: TestClient, db: sqlite3.Connection) -> None:
    src, dst = add_party(db, "Test Shop One"), add_party(db, "Test Shop Two")
    before = count(db, "party")
    merge(client, src, dst)
    assert count(db, "party") == before
    assert (pointer(db, src), pointer(db, dst)) == (dst, None)
    got = db.execute("SELECT source_id, target_id, undone_at FROM party_merge").fetchall()
    assert [tuple(r) for r in got] == [(src, dst, None)]


def test_the_merge_records_each_thing_it_moved(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src, dst, third = add_party(db, "Pat One", "person"), add_party(db, "Pat Won", "person"), add_party(db, "Test Shop")
    as_payee, as_person = give(db, acc, src, 1), give(db, acc, third, 2)
    db.execute('UPDATE "transaction" SET person_id = ?, person_source = \'link\' WHERE id = ?', (src, as_person))
    stays = give(db, acc, third, 3)
    a1 = parties.add_alias(db, src, "vpa", "pat.one@oktest", "auto")
    a2 = parties.add_alias(db, src, "name", "Pat One", "auto")
    parties.add_alias(db, third, "vpa", "shop@oktest", "auto")
    s = series(db, acc, src)
    series(db, acc, third, 70000)
    sid = links_repo.create_save(db, "link", src)
    links_repo.set_owner(db, a1.id, src, sid)

    merge(client, src, dst)

    assert items(db) == {("alias", a1.id), ("alias", a2.id), ("payee_row", as_payee), ("person_row", as_person),
                         ("owner", a1.id), ("series", s)}
    assert ("payee_row", stays) not in items(db)


def test_what_moved_is_the_targets_and_the_rest_is_untouched(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src, dst, third = add_party(db, "Pat One", "person"), add_party(db, "Pat Won", "person"), add_party(db, "Test Shop")
    t1, t2 = give(db, acc, src, 1), give(db, acc, third, 2, source="manual")
    db.execute('UPDATE "transaction" SET person_id = ?, person_source = \'link\' WHERE id = ?', (src, t2))
    alias = parties.add_alias(db, src, "vpa", "pat.one@oktest", "auto")
    s = series(db, acc, src)
    other = series(db, acc, third, 70000)
    links_repo.set_owner(db, alias.id, src, links_repo.create_save(db, "link", src))

    merge(client, src, dst)

    assert [tuple(r) for r in db.execute('SELECT id, party_id, person_id, party_source, person_source'
                                         ' FROM "transaction" ORDER BY id')] == [
        (t1, dst, None, "auto", None), (t2, third, dst, "manual", "link")]
    assert parties.list_aliases(db, dst)[0].value == "pat.one@oktest" and parties.list_aliases(db, src) == []
    assert links_repo.owner_of(db, alias.id) == dst
    assert [tuple(r) for r in db.execute("SELECT id, party_id FROM recurring_series ORDER BY id")] == [
        (s, dst), (other, third)]


def test_the_link_saves_of_a_merged_person_survive(client: TestClient, db: sqlite3.Connection) -> None:
    pat, sam = add_party(db, "Pat One", "person"), add_party(db, "Sam Two", "person")
    ids = rows(db, PAT, 2)
    s = ok(save(client, pat, ids))["save_id"]
    merge(client, pat, sam)
    assert db.execute("SELECT count(*) FROM link_save WHERE id = ?", (s,)).fetchone()[0] == 1
    assert owners(db) == [("pat.one@oktest", sam)]
    assert [person_of(db, i) for i in ids] == [(sam, "link")] * 2


def test_undoing_a_link_after_its_person_was_merged_still_takes_it_back(
        client: TestClient, db: sqlite3.Connection) -> None:
    pat, sam = add_party(db, "Pat One", "person"), add_party(db, "Sam Two", "person")
    ids = rows(db, PAT, 3)
    s = ok(save(client, pat, ids))["save_id"]
    merge(client, pat, sam)
    undone = ok(client.post(f"/api/people/links/{s}/undo"))
    assert (undone["restored"], undone["kept"], undone["owners_removed"]) == (3, 0, 1)
    assert [person_of(db, i) for i in ids] == [(None, None)] * 3
    assert owners(db) == []


def test_undoing_a_link_that_replaced_a_merged_persons_link_gives_the_merged_into_person(
        client: TestClient, db: sqlite3.Connection) -> None:
    pat, sam, kim = (add_party(db, n, "person") for n in ("Pat One", "Sam Two", "Kim Three"))
    ids = rows(db, PAT, 2)
    ok(save(client, pat, ids))
    second = ok(save(client, kim, ids))["save_id"]
    merge(client, pat, sam)
    ok(client.post(f"/api/people/links/{second}/undo"))
    assert [person_of(db, i) for i in ids] == [(sam, "link")] * 2


def test_undoing_a_takeover_after_the_old_owner_was_merged_gives_the_id_to_who_they_became(
        client: TestClient, db: sqlite3.Connection) -> None:
    pat, sam, kim = (add_party(db, n, "person") for n in ("Pat One", "Sam Two", "Kim Three"))
    ids = rows(db, PAT, 2)
    ok(save(client, pat, ids))
    take = ok(save(client, kim, ids))["save_id"]
    merge(client, pat, sam)
    ok(client.post(f"/api/people/links/{take}/undo"))
    assert owners(db) == [("pat.one@oktest", sam)]


def test_a_merged_party_is_neither_merged_nor_merged_into_again(client: TestClient, db: sqlite3.Connection) -> None:
    src, dst, other = add_party(db, "Test Shop One"), add_party(db, "Test Shop Two"), add_party(db, "Test Shop Three")
    merge(client, src, dst)
    refused(client.post(f"/api/parties/{src}/merge", json={"into": other}), 404, "unknown_party")
    refused(client.post(f"/api/parties/{other}/merge", json={"into": src}), 404, "unknown_party")
    refused(client.patch(f"/api/parties/{src}", json={"name": "Else"}), 404, "unknown_party")


def test_nothing_can_be_linked_marked_or_ticked_for_a_merged_party(client: TestClient, db: sqlite3.Connection) -> None:
    pat, sam = add_party(db, "Pat One", "person"), add_party(db, "Sam Two", "person")
    shop, other = add_party(db, "Test Shop One"), add_party(db, "Test Shop Two")
    t = rows(db, SAM, 1)
    merge(client, pat, sam)
    merge(client, shop, other)
    refused(save(client, pat, t), 400, "unknown_person")
    refused(client.post("/api/people/mine", json={"payee_id": shop}), 404, "unknown_payee")
    with pytest.raises(UnknownPerson):
        people.require(db, pat)
    with pytest.raises(UnknownPayee):
        people.rows_to_tick(db, [shop])


def test_a_business_key_of_a_merged_payee_leads_to_the_one_it_joined(client: TestClient, db: sqlite3.Connection) -> None:
    a = parties.create_party(db, "merchant", "Test Brand One", "test_brand").id
    b, c = add_party(db, "Test Brand Two"), add_party(db, "Test Brand Three")
    merge(client, a, b)
    found = parties.find_party_by_entity_key(db, "test_brand")
    assert found is not None and found.id == b
    merge(client, b, c)
    found = parties.find_party_by_entity_key(db, "test_brand")
    assert found is not None and found.id == c
    assert parties.resolve(db, a) == c and parties.resolve(db, c) == c


def test_a_person_can_be_added_again_under_the_name_of_a_merged_one(client: TestClient, db: sqlite3.Connection) -> None:
    pat, sam = add_party(db, "Pat One", "person"), add_party(db, "Sam Two", "person")
    merge(client, pat, sam)
    added, created = people.add(db, "pat one")
    assert created and added.id not in (pat, sam)


# The queries that can return a party. One that is not listed here must be added, with its check, or the test below fails.
WALKED: dict[str, Callable[[sqlite3.Connection, int, int], list[int]]] = {
    "get_party": lambda c, s, d: [p.id for p in [parties.get_party(c, s)] if p],
    "parties_by_id": lambda c, s, d: list(parties.parties_by_id(c, [s, d])),
    "find_party_by_entity_key": lambda c, s, d: [p.id for p in [parties.find_party_by_entity_key(c, "walk_key")] if p],
    "find_party_by_alias": lambda c, s, d: [p.id for p in [parties.find_party_by_alias(c, "vpa", "walk@oktest")] if p],
    "find_for_narration": lambda c, s, d: [p.id for p in [parties.find_for_narration(
        c, narration.parse("UPI-WALK-WALK@OKTEST-TEST0000001-612345678901-X"))] if p],
    "list_people": lambda c, s, d: [p.id for p in parties.list_people(c)],
    "find_person_by_name": lambda c, s, d: [p.id for p in [parties.find_person_by_name(c, "Walk Source")] if p],
    "find_person_by_name_except": lambda c, s, d: [p.id for p in [parties.find_person_by_name_except(
        c, "Walk Source", d)] if p],
    "party_stats": lambda c, s, d: [p.id for p in parties.party_stats(c)] + [p.id for p in parties.party_stats(
        c, "person")] + [p.id for p in parties.party_stats(c, party_id=s)],
    "payee_names": lambda c, s, d: [i for i, _, _ in measure.payee_names(c)],
    "people_service": lambda c, s, d: [p.id for p in people.people(c)],
}
NOT_QUERIES = {"get_self_party", "create_party", "rename_party", "normalise_alias", "add_alias", "narration_keys",
               "claim_holder_name", "list_aliases", "find_alias", "shared_series", "count_series", "move_party",
               "mark_merged", "resolve",
               # the merge log: it names the merged source on purpose
               "get_merge", "has_later_merge", "restore_moved", "finish_merge", "recent_merges",
               # aliases by their own id, and the time Find matches was last pressed: neither returns a party
               "list_vpa_aliases", "delete_alias", "set_offers_checked", "offers_last_checked",
               # the answers "not one business": they hold ids, and the offers that read them skip a merged payee
               "keep_apart", "undo_keep_apart", "are_apart", "apart_pairs"}


def test_every_query_that_returns_a_party_skips_a_merged_one(client: TestClient, db: sqlite3.Connection) -> None:
    public = {n for n, f in vars(parties).items()
              if inspect.isfunction(f) and f.__module__ == parties.__name__ and not n.startswith("_")}
    assert public <= set(WALKED) | NOT_QUERIES, sorted(public - set(WALKED) - NOT_QUERIES)

    src = parties.create_party(db, "person", "Walk Source", "walk_key").id
    dst = add_party(db, "Walk Target", "person")
    parties.add_alias(db, src, "vpa", "walk@oktest", "auto")
    merge(client, src, dst)
    for name, query in WALKED.items():
        got = query(db, src, dst)
        assert src not in got, name
    assert WALKED["find_party_by_alias"](db, src, dst) == [dst]
    assert WALKED["find_party_by_entity_key"](db, src, dst) == [dst]
    assert WALKED["find_for_narration"](db, src, dst) == [dst]


def test_the_lists_on_the_screen_skip_a_merged_party(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    src, dst = add_party(db, "Pat One", "person"), add_party(db, "Pat Won", "person")
    give(db, acc, src, 1)
    merge(client, src, dst)
    assert src not in [p["id"] for p in ok(client.get("/api/parties"))["items"]]
    assert src not in [p["id"] for p in ok(client.get("/api/parties", params={"kind": "person"}))["items"]]
    assert [p["id"] for p in ok(client.get("/api/people"))["items"]] == [dst]


def test_a_failure_part_way_through_a_merge_records_nothing(
        client: TestClient, db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    acc = add_account(db)
    src, dst = add_party(db, "Source"), add_party(db, "Target")
    t = give(db, acc, src, 1)
    parties.add_alias(db, src, "vpa", "src@test", "auto")

    def boom(*_: object) -> None:
        raise RuntimeError("disk full")

    monkeypatch.setattr(parties, "mark_merged", boom)
    with pytest.raises(RuntimeError):
        client.post(f"/api/parties/{src}/merge", json={"into": dst})
    assert db.execute('SELECT party_id FROM "transaction" WHERE id = ?', (t,)).fetchone()[0] == src
    assert [a.value for a in parties.list_aliases(db, src)] == ["src@test"]
    assert (count(db, "party_merge"), count(db, "party_merge_item"), pointer(db, src)) == (0, 0, None)
