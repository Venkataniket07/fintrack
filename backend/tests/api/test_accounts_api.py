"""/api/accounts (task 3.1): list with the latest snapshot, create, edit, and the own-name alias that is
saved only when the user confirms it. All data is invented."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.repo import accounts, parties
from app.repo.db import connect

EMPTY = {"snapshot": None, "holder_name": None, "holder_name_status": None}


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sqlite3.Connection]:
    """A tmp database that the API opens too; the test inspects it through this connection."""
    monkeypatch.setattr(config, "DB_URL", f"sqlite:///{(tmp_path / 'api.db').as_posix()}")
    conn = connect()
    yield conn
    conn.close()


@pytest.fixture
def client(db: sqlite3.Connection) -> TestClient:
    return TestClient(app)


def create(client: TestClient, **fields: Any) -> dict[str, Any]:
    body = {"kind": "savings", "name": "Test Savings", "bank": "hdfc"} | fields
    r = client.post("/api/accounts", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def suggest(db: sqlite3.Connection, account_id: int, name: str = "Test User One") -> None:
    assert accounts.suggest_holder_name(db, account_id, name)


def own_alias(db: sqlite3.Connection, name: str = "Test User One") -> parties.Party | None:
    return parties.find_party_by_alias(db, "name", name)


# --- list and create ---

def test_empty_list(client: TestClient) -> None:
    r = client.get("/api/accounts")
    assert (r.status_code, r.json()) == (200, [])


def test_create_returns_the_account_and_lists_it(client: TestClient) -> None:
    got = create(client, name="  Test Savings ", account_no_masked="XXXX0001")
    assert got == {"id": got["id"], "kind": "savings", "bank": "hdfc", "name": "Test Savings",
                   "account_no_masked": "XXXX0001", "parent_account_id": None} | EMPTY
    assert client.get("/api/accounts").json() == [got]


def test_cash_has_no_bank(client: TestClient) -> None:
    assert create(client, kind="cash", name="Test Wallet", bank=None)["bank"] is None
    r = client.post("/api/accounts", json={"kind": "cash", "name": "Test Wallet Two", "bank": "hdfc"})
    assert r.status_code == 400 and "bank" in r.json()["detail"]


@pytest.mark.parametrize("body", [
    {"kind": "fd", "name": "Test"},
    {"kind": "savings", "name": "   "},
    {"kind": "savings"},
    {"kind": "savings", "name": "Test", "owner_party_id": 5},  # the owner is always the user
])
def test_bad_create_is_rejected(client: TestClient, body: dict[str, Any]) -> None:
    assert client.post("/api/accounts", json=body).status_code == 422
    assert client.get("/api/accounts").json() == []


def test_deposit_may_point_at_a_savings_account(client: TestClient) -> None:
    sav = create(client, bank="sbi")
    mod = create(client, kind="deposit", name="Test SBI MOD", bank="sbi", parent_account_id=sav["id"])
    assert mod["parent_account_id"] == sav["id"]
    assert create(client, kind="deposit", name="Test FD", bank="sbi")["parent_account_id"] is None


def test_parent_rules(client: TestClient) -> None:
    sav = create(client)
    mod = create(client, kind="deposit", name="Test MOD", parent_account_id=sav["id"])

    def refused(**fields: Any) -> str:
        r = client.post("/api/accounts", json={"kind": "deposit", "name": "Test Other", "bank": "sbi"} | fields)
        assert r.status_code == 400, r.text
        return r.json()["detail"]

    assert "not found" in refused(parent_account_id=9999)
    assert "savings or current" in refused(parent_account_id=mod["id"])  # chains and cycles cannot form
    r = client.post("/api/accounts", json={"kind": "current", "name": "Test Current", "parent_account_id": sav["id"]})
    assert r.status_code == 400 and "deposit" in r.json()["detail"]
    assert len(client.get("/api/accounts").json()) == 2


# --- snapshots ---

def test_list_shows_the_latest_snapshot_in_paise(client: TestClient, db: sqlite3.Connection) -> None:
    sav = create(client, bank="sbi")
    mod = create(client, kind="deposit", name="Test MOD", bank="sbi", parent_account_id=sav["id"])
    empty = create(client, name="Test Savings Two")
    imp = db.execute(
        'INSERT INTO "import" (account_id, bank, bank_source, bank_confidence, file_name, file_hash, file_type,'
        " rows_new, rows_duplicate, balance_check, balance_breaks, status, created_at)"
        " VALUES (?, 'sbi', 'detected', 90, 'a.xlsx', ?, 'xlsx', 0, 0, 'pass', 0, 'active', '2026-01-01T00:00:00+00:00')",
        (mod["id"], "0" * 64)).lastrowid
    accounts.add_snapshot(db, mod["id"], "2026-03-31", 32_000_000, "statement_header", imp)
    accounts.add_snapshot(db, mod["id"], "2026-05-31", 33_100_050, "manual")
    accounts.add_snapshot(db, sav["id"], "2026-05-31", -150, "manual")  # an overdrawn balance keeps its sign
    got = {a["id"]: a for a in client.get("/api/accounts").json()}
    assert got[mod["id"]]["snapshot"] == {"snapshot_date": "2026-05-31", "balance_paise": 33_100_050, "source": "manual"}
    assert got[sav["id"]]["snapshot"] == {"snapshot_date": "2026-05-31", "balance_paise": -150, "source": "manual"}
    assert got[empty["id"]]["snapshot"] is None


# --- edit ---

def test_patch_changes_only_the_fields_sent(client: TestClient) -> None:
    a = create(client, account_no_masked="XXXX0001")
    r = client.patch(f"/api/accounts/{a['id']}", json={"name": " Test Savings Two "})
    assert (r.status_code, r.json()) == (200, a | {"name": "Test Savings Two"})  # the number is untouched
    r = client.patch(f"/api/accounts/{a['id']}", json={"account_no_masked": None})
    assert r.json()["account_no_masked"] is None and r.json()["name"] == "Test Savings Two"
    r = client.patch(f"/api/accounts/{a['id']}", json={})
    assert r.status_code == 200 and r.json()["name"] == "Test Savings Two"


@pytest.mark.parametrize("body", [{"name": "  "}, {"kind": "current"}, {"bank": "sbi"}, {"id": 7}])
def test_patch_refuses_blank_names_and_fixed_fields(client: TestClient, body: dict[str, Any]) -> None:
    a = create(client)
    assert client.patch(f"/api/accounts/{a['id']}", json=body).status_code == 422
    assert client.get("/api/accounts").json() == [a]


def test_patch_parent_follows_the_create_rules(client: TestClient) -> None:
    sav = create(client, bank="sbi")
    mod = create(client, kind="deposit", name="Test MOD", bank="sbi")
    r = client.patch(f"/api/accounts/{mod['id']}", json={"parent_account_id": sav["id"]})
    assert r.status_code == 200 and r.json()["parent_account_id"] == sav["id"]
    assert client.patch(f"/api/accounts/{mod['id']}", json={"parent_account_id": None}).json()["parent_account_id"] is None
    assert client.patch(f"/api/accounts/{mod['id']}", json={"parent_account_id": mod["id"]}).status_code == 400
    assert client.patch(f"/api/accounts/{mod['id']}", json={"parent_account_id": 9999}).status_code == 400
    assert client.patch(f"/api/accounts/{sav['id']}", json={"parent_account_id": mod["id"]}).status_code == 400


def test_patch_unknown_account(client: TestClient) -> None:
    assert client.patch("/api/accounts/9999", json={"name": "Test Nobody"}).status_code == 404


# --- own-name alias: saved only on confirm ---

def test_suggestion_is_listed_but_not_saved(client: TestClient, db: sqlite3.Connection) -> None:
    a = create(client)
    suggest(db, a["id"])
    got = client.get("/api/accounts").json()[0]
    assert (got["holder_name"], got["holder_name_status"]) == ("Test User One", "suggested")
    client.get("/api/accounts")
    client.patch(f"/api/accounts/{a['id']}", json={"name": "Test Savings Two"})
    assert own_alias(db) is None  # listing and editing never decide for the user
    assert parties.list_aliases(db, parties.get_self_party(db).id) == []


def test_confirm_saves_the_alias(client: TestClient, db: sqlite3.Connection) -> None:
    a = create(client)
    suggest(db, a["id"])
    r = client.post(f"/api/accounts/{a['id']}/own-name/confirm")
    assert r.status_code == 200
    assert (r.json()["holder_name"], r.json()["holder_name_status"]) == ("Test User One", "confirmed")
    assert own_alias(db) == parties.get_self_party(db)


def test_reject_saves_nothing_and_is_remembered(client: TestClient, db: sqlite3.Connection) -> None:
    a = create(client)
    suggest(db, a["id"])
    r = client.post(f"/api/accounts/{a['id']}/own-name/reject")
    assert r.status_code == 200 and r.json()["holder_name_status"] == "rejected"
    assert own_alias(db) is None
    assert accounts.suggest_holder_name(db, a["id"], "Test User One") is False


def test_decisions_need_a_pending_suggestion(client: TestClient, db: sqlite3.Connection) -> None:
    a = create(client)
    for action in ("confirm", "reject"):
        r = client.post(f"/api/accounts/{a['id']}/own-name/{action}")
        assert r.status_code == 409 and "suggestion" in r.json()["detail"]
        assert client.post(f"/api/accounts/9999/own-name/{action}").status_code == 404
    suggest(db, a["id"])
    client.post(f"/api/accounts/{a['id']}/own-name/confirm")
    assert client.post(f"/api/accounts/{a['id']}/own-name/confirm").status_code == 409
    assert client.post(f"/api/accounts/{a['id']}/own-name/reject").status_code == 409


def test_alias_that_belongs_to_someone_else_is_a_conflict(client: TestClient, db: sqlite3.Connection) -> None:
    other = parties.create_party(db, "person", "Test Person Two")
    parties.add_alias(db, other.id, "name", "test user one", "auto")
    a = create(client)
    suggest(db, a["id"])
    r = client.post(f"/api/accounts/{a['id']}/own-name/confirm")
    assert r.status_code == 409 and "another party" in r.json()["detail"]
    assert client.get("/api/accounts").json()[0]["holder_name_status"] == "suggested"
    assert client.post(f"/api/accounts/{a['id']}/own-name/reject").status_code == 200  # the way out
