"""GET /api/people/recent: the links and merges that can still be undone, newest first. All data is invented."""

import sqlite3
from typing import Any

from fastapi.testclient import TestClient

from tests.api.test_link_save import PAT, SAM, ok, rows, save
from tests.api.test_merge_undo import merge
from tests.api.test_parties_api import give
from tests.repo.conftest import add_account, add_party


def recent(client: TestClient) -> list[dict[str, Any]]:
    return ok(client.get("/api/people/recent"))["items"]


def test_needs_a_session(anon: TestClient) -> None:
    assert anon.get("/api/people/recent").status_code == 401


def test_nothing_is_listed_before_any_link_or_merge(client: TestClient) -> None:
    assert recent(client) == []


def test_a_link_lists_the_person_the_payee_the_rows_and_the_upi_ids_with_the_save_that_undoes_it(
        client: TestClient, db: sqlite3.Connection) -> None:
    ids = rows(db, PAT, 3)
    pat = add_party(db, "Test Pat", "person")
    saved = ok(save(client, pat, ids))
    (item,) = recent(client)
    assert item["kind"] == "link" and item["id"] == saved["save_id"]
    assert item["name"] == "Test Pat" and item["source"] is None
    assert item["rows"] == 3 and item["upi_ids"] == 1 and len(item["payees"]) == 1
    assert item["at"].startswith("20") and "T" in item["at"]


def test_an_undone_link_is_not_listed(client: TestClient, db: sqlite3.Connection) -> None:
    pat = add_party(db, "Test Pat", "person")
    saved = ok(save(client, pat, rows(db, PAT, 2)))
    ok(client.post(f"/api/people/links/{saved['save_id']}/undo"))
    assert recent(client) == []


def test_a_payee_marked_as_yours_is_not_a_recent_link(client: TestClient, db: sqlite3.Connection) -> None:
    rows(db, PAT, 2)
    payee = db.execute("SELECT id FROM party WHERE kind = 'merchant' LIMIT 1").fetchone()[0]
    ok(client.post("/api/people/mine", json={"payee_id": payee}))
    assert recent(client) == []


def test_a_merge_lists_both_names_and_what_moved_with_the_merge_that_undoes_it(
        client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    old, kept = add_party(db, "Test Shop Old"), add_party(db, "Test Shop")
    give(db, acc, old, 1)
    give(db, acc, old, 2)
    db.execute("INSERT INTO party_alias (party_id, kind, value, source) VALUES (?, 'name', 'test shop old', 'auto')",
               (old,))
    merge_id = merge(client, old, kept)
    (item,) = recent(client)
    assert (item["kind"], item["id"], item["name"], item["source"]) == ("merge", merge_id, "Test Shop", "Test Shop Old")
    assert item["rows"] == 2 and item["names"] == 1
    ok(client.post(f"/api/parties/merges/{merge_id}/undo"))
    assert recent(client) == []


def test_links_and_merges_come_newest_first(client: TestClient, db: sqlite3.Connection) -> None:
    pat, sam = add_party(db, "Test Pat", "person"), add_party(db, "Test Sam", "person")
    first = ok(save(client, pat, rows(db, PAT, 2)))["save_id"]
    acc = add_account(db)
    a, b = add_party(db, "Test Shop Old"), add_party(db, "Test Shop")
    give(db, acc, a, 5)
    merged = merge(client, a, b)
    last = ok(save(client, sam, rows(db, SAM, 2)))["save_id"]
    assert [(i["kind"], i["id"]) for i in recent(client)] == [("link", last), ("merge", merged), ("link", first)]
