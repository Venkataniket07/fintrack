"""POST /api/recurring/find: look for repeating payments again, on demand. It suggests and never confirms. All data is
invented."""

import sqlite3
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.services import recurring as service
from tests.repo.conftest import add_account, add_party, add_txn

DAYS = ("2026-01-05", "2026-02-05", "2026-03-05")


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "today", lambda: date(2026, 4, 20))


def pay(db: sqlite3.Connection, account: int, party: int, days: tuple[str, ...] = DAYS, amount: int = 1_500_000) -> None:
    ids = [add_txn(db, account, "debit", amount, d, narration=f"NACH-TEST LOAN {d}") for d in days]
    db.executemany('UPDATE "transaction" SET party_id = ? WHERE id = ?', [(party, i) for i in ids])


def find(client: TestClient) -> dict[str, Any]:
    r = client.post("/api/recurring/find")
    assert r.status_code == 200, r.text
    return r.json()


def statuses(client: TestClient) -> list[str]:
    return [s["status"] for s in client.get("/api/recurring").json()["items"]]


def test_it_needs_a_session(anon: TestClient) -> None:
    assert anon.post("/api/recurring/find").status_code == 401


def test_it_suggests_what_the_rows_support_and_confirms_nothing(client: TestClient, db: sqlite3.Connection) -> None:
    pay(db, add_account(db), add_party(db, "Test Loan Company"))
    assert statuses(client) == []
    assert find(client) == {"added": 1, "kept": 0, "removed": 0}
    assert statuses(client) == ["suggested"]


def test_asking_again_keeps_the_suggestion_and_adds_nothing(client: TestClient, db: sqlite3.Connection) -> None:
    pay(db, add_account(db), add_party(db, "Test Loan Company"))
    find(client)
    assert find(client) == {"added": 0, "kept": 1, "removed": 0}
    assert statuses(client) == ["suggested"]


def test_it_says_so_when_there_is_nothing_to_find(client: TestClient) -> None:
    assert find(client) == {"added": 0, "kept": 0, "removed": 0}


def test_a_series_the_user_turned_down_is_not_suggested_again(client: TestClient, db: sqlite3.Connection) -> None:
    pay(db, add_account(db), add_party(db, "Test Loan Company"))
    find(client)
    sid = client.get("/api/recurring").json()["items"][0]["id"]
    assert client.post(f"/api/recurring/{sid}/dismiss").status_code == 200
    assert find(client) == {"added": 0, "kept": 0, "removed": 0}
    assert statuses(client) == ["dismissed"]
