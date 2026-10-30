"""Merging two payees that have the same recurring payment: the preview says how many series there are before and after,
the merge asks instead of refusing, the two series become one, and Undo brings both back. All data is invented."""

import sqlite3
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.services import recurring as recurring_service
from tests.api.test_merge_undo import snapshot
from tests.api.test_parties_api import give, ok, refused
from tests.repo.conftest import NOW, add_account, add_party, insert


def make_series(db: sqlite3.Connection, acc: int, party: int, days: tuple[int, ...], amount: int = 50000,
                status: str = "suggested", cadence: str = "monthly") -> int:
    """A series of `party` with one row on each of the given days of February."""
    sid = insert(
        db,
        "INSERT INTO recurring_series (account_id, party_id, direction, cadence, expected_amount_paise, status,"
        " decided_at, created_at) VALUES (?, ?, 'debit', ?, ?, ?, ?, ?)",
        (acc, party, cadence, amount, status, None if status == "suggested" else NOW, NOW))
    for day in days:
        t = give(db, acc, party, day, amount=amount)
        db.execute("INSERT INTO recurring_series_txn (transaction_id, series_id, account_id, direction)"
                   " VALUES (?, ?, ?, 'debit')", (t, sid, acc))
    return sid


def occurrences(db: sqlite3.Connection, series_id: int) -> int:
    return int(db.execute("SELECT count(*) FROM recurring_series_txn WHERE series_id = ?", (series_id,)).fetchone()[0])


def listed(client: TestClient) -> list[dict[str, Any]]:
    return ok(client.get("/api/recurring"))["items"]


def preview(client: TestClient, src: int, dst: int) -> Any:
    return client.get(f"/api/parties/{src}/merge-preview", params={"into": dst})


def merge(client: TestClient, src: int, dst: int, accept: bool | None = None) -> Any:
    body: dict[str, Any] = {"into": dst}
    if accept is not None:
        body["accept_shared_series"] = accept
    return client.post(f"/api/parties/{src}/merge", json=body)


@pytest.fixture
def pair(db: sqlite3.Connection) -> tuple[int, int, int]:
    return add_account(db), add_party(db, "Test Shop One"), add_party(db, "Test Shop Two")


def test_the_preview_counts_the_series_before_and_after(client: TestClient, db: sqlite3.Connection,
                                                        pair: tuple[int, int, int]) -> None:
    acc, src, dst = pair
    make_series(db, acc, src, (1, 3))
    make_series(db, acc, dst, (5, 7))
    make_series(db, acc, src, (9, 11), amount=70000)
    got = ok(preview(client, src, dst))
    assert (got["series_before"], got["series_after"]) == (3, 2)
    assert got["shared"] == [{
        "account_id": acc, "account_name": "Test Savings", "direction": "debit", "cadence": "monthly",
        "amount_paise": 50000, "source_status": "suggested", "target_status": "suggested"}]


def test_the_preview_of_payees_with_nothing_in_common_changes_no_count(
        client: TestClient, db: sqlite3.Connection, pair: tuple[int, int, int]) -> None:
    acc, src, dst = pair
    make_series(db, acc, src, (1, 3), amount=40000)
    make_series(db, acc, dst, (5, 7))
    got = ok(preview(client, src, dst))
    assert (got["series_before"], got["series_after"], got["shared"]) == (2, 2, [])


def test_the_preview_changes_nothing(client: TestClient, db: sqlite3.Connection, pair: tuple[int, int, int]) -> None:
    acc, src, dst = pair
    make_series(db, acc, src, (1, 3))
    make_series(db, acc, dst, (5, 7))
    before = snapshot(db)
    ok(preview(client, src, dst))
    assert snapshot(db) == before


def test_the_preview_refuses_what_the_merge_refuses(client: TestClient, db: sqlite3.Connection) -> None:
    shop, pat = add_party(db, "Test Shop One"), add_party(db, "Pat One", "person")
    refused(preview(client, shop, shop), 400, "same_party")
    refused(preview(client, shop, 999), 404, "unknown_party")
    refused(preview(client, pat, shop), 400, "person_into_other")


def test_a_shared_series_asks_instead_of_going_on(client: TestClient, db: sqlite3.Connection,
                                                  pair: tuple[int, int, int]) -> None:
    acc, src, dst = pair
    make_series(db, acc, src, (1, 3))
    make_series(db, acc, dst, (5, 7))
    before = snapshot(db)
    for accept in (None, False):
        r = merge(client, src, dst, accept)
        refused(r, 409, "series_clash")
        assert "2" in r.json()["detail"]["message"] and "1" in r.json()["detail"]["message"]
    assert snapshot(db) == before


def test_when_you_say_yes_the_two_become_one_with_all_the_rows(client: TestClient, db: sqlite3.Connection,
                                                              pair: tuple[int, int, int]) -> None:
    acc, src, dst = pair
    folded = make_series(db, acc, src, (1, 3))
    kept = make_series(db, acc, dst, (5, 7))
    counted = ok(preview(client, src, dst))["series_after"]

    out = ok(merge(client, src, dst, True))

    assert out["merge_id"] and len(listed(client)) == counted == 1
    only = listed(client)[0]
    assert (only["id"], only["party_id"], only["occurrences"]) == (kept, dst, 4)
    refused(client.post(f"/api/recurring/{folded}/dismiss"), 404, "unknown_series")  # the folded one is out of reach


def test_the_preview_count_is_the_count_after_with_a_mix_of_shared_and_other_series(
        client: TestClient, db: sqlite3.Connection, pair: tuple[int, int, int]) -> None:
    acc, src, dst = pair
    make_series(db, acc, src, (1, 3))
    make_series(db, acc, src, (9, 11), amount=70000)
    make_series(db, acc, dst, (5, 7))
    make_series(db, acc, dst, (13, 15), cadence="weekly", amount=20000)
    got = ok(preview(client, src, dst))
    assert (got["series_before"], got["series_after"]) == (4, 3)
    ok(merge(client, src, dst, True))
    assert len(listed(client)) == 3
    assert sorted(s["party_id"] for s in listed(client)) == [dst] * 3


def test_undo_brings_back_both_series_and_their_rows_exactly(client: TestClient, db: sqlite3.Connection,
                                                            pair: tuple[int, int, int]) -> None:
    acc, src, dst = pair
    make_series(db, acc, src, (1, 3), status="confirmed")
    make_series(db, acc, src, (9, 11), amount=70000)
    make_series(db, acc, dst, (5, 7))
    before = snapshot(db)
    series_rows = "SELECT * FROM recurring_series ORDER BY id"
    members = "SELECT * FROM recurring_series_txn ORDER BY transaction_id"
    state = ([tuple(r) for r in db.execute(series_rows)], [tuple(r) for r in db.execute(members)])

    m = ok(merge(client, src, dst, True))["merge_id"]
    assert snapshot(db) != before
    undone = ok(client.post(f"/api/parties/merges/{m}/undo"))

    assert undone["kept"] == []
    assert snapshot(db) == before
    assert ([tuple(r) for r in db.execute(series_rows)], [tuple(r) for r in db.execute(members)]) == state
    assert len(listed(client)) == 3


def test_the_series_that_stays_keeps_its_own_status(client: TestClient, db: sqlite3.Connection,
                                                   pair: tuple[int, int, int]) -> None:
    acc, src, dst = pair
    folded = make_series(db, acc, src, (1, 3), status="confirmed")
    kept = make_series(db, acc, dst, (5, 7), status="dismissed")
    m = ok(merge(client, src, dst, True))["merge_id"]
    assert [(s["id"], s["status"]) for s in listed(client)] == [(kept, "dismissed")]
    ok(client.post(f"/api/parties/merges/{m}/undo"))
    assert {s["id"]: s["status"] for s in listed(client)} == {folded: "confirmed", kept: "dismissed"}


def test_a_detector_run_in_between_loses_neither_series(client: TestClient, db: sqlite3.Connection,
                                                       pair: tuple[int, int, int]) -> None:
    acc, src, dst = pair
    folded = make_series(db, acc, src, (1, 3))
    kept = make_series(db, acc, dst, (5, 7))
    m = ok(merge(client, src, dst, True))["merge_id"]
    recurring_service.run_detector(db)
    assert db.execute("SELECT count(*) FROM recurring_series WHERE id IN (?, ?)", (folded, kept)).fetchone()[0] == 2
    ok(client.post(f"/api/parties/merges/{m}/undo"))
    assert db.execute("SELECT dropped_into_id FROM recurring_series WHERE id = ?", (folded,)).fetchone()[0] is None
    assert occurrences(db, folded) == 2


def test_a_folded_series_is_in_no_list_or_count(client: TestClient, db: sqlite3.Connection,
                                               pair: tuple[int, int, int]) -> None:
    from app.repo import measure
    from app.repo import recurring as repo
    acc, src, dst = pair
    folded = make_series(db, acc, src, (1, 3))
    make_series(db, acc, dst, (5, 7))
    ok(merge(client, src, dst, True))
    assert folded not in [s.id for s in repo.list_series(db)] and repo.get_series(db, folded) is None
    assert folded not in [s.id for s in repo.list_series(db, "suggested")]
    assert measure.series_counts(db) == {"suggested": 1, "confirmed": 0, "dismissed": 0}


def test_a_merge_without_a_shared_series_needs_no_yes(client: TestClient, db: sqlite3.Connection,
                                                     pair: tuple[int, int, int]) -> None:
    acc, src, dst = pair
    s = make_series(db, acc, src, (1, 3), amount=40000)
    make_series(db, acc, dst, (5, 7))
    ok(merge(client, src, dst))
    assert db.execute("SELECT party_id, dropped_into_id FROM recurring_series WHERE id = ?", (s,)).fetchone()[:] == (
        dst, None)


def test_a_failure_part_way_through_a_shared_merge_changes_nothing(
        client: TestClient, db: sqlite3.Connection, pair: tuple[int, int, int],
        monkeypatch: pytest.MonkeyPatch) -> None:
    from app.repo import parties
    acc, src, dst = pair
    make_series(db, acc, src, (1, 3))
    make_series(db, acc, dst, (5, 7))
    before = snapshot(db)

    def boom(*_: object) -> None:
        raise RuntimeError("disk full")

    monkeypatch.setattr(parties, "mark_merged", boom)
    with pytest.raises(RuntimeError):
        merge(client, src, dst, True)
    assert snapshot(db) == before
    assert db.execute("SELECT count(*) FROM recurring_series WHERE dropped_into_id IS NOT NULL").fetchone()[0] == 0
