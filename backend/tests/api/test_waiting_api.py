"""`GET /api/waiting` says how many things wait for a decision, for the sidebar: recurring series suggested and not
yet confirmed, transfers suggested and not yet confirmed, and payees offered for a merge. Decided ones, and a series a merge folded into another,
are not counted. Invented data."""

import sqlite3

from fastapi.testclient import TestClient

from tests.repo.conftest import NOW, add_account, add_link, add_party, add_txn, insert


def add_series(db: sqlite3.Connection, acc: int, party: int, amount: int, status: str,
               dropped_into: int | None = None) -> int:
    return insert(
        db,
        "INSERT INTO recurring_series (account_id, party_id, direction, cadence, expected_amount_paise, status,"
        " decided_at, created_at, dropped_into_id) VALUES (?, ?, 'debit', 'monthly', ?, ?, ?, ?, ?)",
        (acc, party, amount, status, None if status == "suggested" else NOW, NOW, dropped_into))


def test_needs_a_session(anon: TestClient) -> None:
    assert anon.get("/api/waiting").status_code == 401


def test_nothing_waits_in_an_empty_database(client: TestClient) -> None:
    r = client.get("/api/waiting")
    assert r.status_code == 200
    assert r.json() == {"recurring": 0, "transfers": 0, "people": 0}


def test_counts_only_suggested_series(client: TestClient, db: sqlite3.Connection) -> None:
    acc, shop = add_account(db), add_party(db, "Test Shop")
    keep = add_series(db, acc, shop, 10_000, "confirmed")
    add_series(db, acc, shop, 20_000, "suggested")
    add_series(db, acc, shop, 30_000, "suggested")
    add_series(db, acc, shop, 40_000, "dismissed")
    add_series(db, acc, shop, 50_000, "suggested", dropped_into=keep)
    assert client.get("/api/waiting").json()["recurring"] == 2


def test_counts_only_suggested_transfers(client: TestClient, db: sqlite3.Connection) -> None:
    a, b = add_account(db), add_account(db, name="Test Other Savings")
    for amount, status in ((1_000, "suggested"), (2_000, "suggested"), (3_000, "confirmed"), (4_000, "rejected")):
        out = add_txn(db, a, "debit", amount, narration=f"UPI-TEST {amount}")
        add_link(db, a, b, amount, debit_txn=out, status=status)
    assert client.get("/api/waiting").json()["transfers"] == 2


def test_the_count_has_a_key_for_people(client: TestClient) -> None:
    assert set(client.get("/api/waiting").json()) == {"recurring", "transfers", "people"}
