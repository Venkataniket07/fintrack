"""A request that cannot get the database's write lock in time is a 503 to retry, not a 500. Invented data."""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import config


def test_a_write_that_waits_too_long_is_503_with_a_retry_time(
    client: TestClient, db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "DB_BUSY_SECONDS", 0.2)
    db.execute("BEGIN IMMEDIATE")  # another writer holds the lock
    try:
        r = client.post("/api/accounts", json={"kind": "savings", "name": "Main"})
    finally:
        db.execute("ROLLBACK")
    assert r.status_code == 503
    assert r.json()["detail"]["code"] == "database_busy"
    assert r.headers["retry-after"] == "2"
    assert client.post("/api/accounts", json={"kind": "savings", "name": "Main"}).status_code == 201  # and free again


def test_a_read_goes_through_while_a_writer_holds_the_lock(client: TestClient, db: sqlite3.Connection) -> None:
    db.execute("BEGIN IMMEDIATE")
    try:
        assert client.get("/api/accounts").status_code == 200
    finally:
        db.execute("ROLLBACK")


def test_any_other_database_error_is_still_a_500_with_a_reference(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(*_a: object, **_k: object) -> list[object]:
        raise sqlite3.OperationalError("no such table: nothing")

    monkeypatch.setattr("app.api.accounts.service.list_accounts", broken)
    with caplog.at_level("ERROR"):
        r = client.get("/api/accounts")
    assert r.status_code == 500
    assert r.json()["detail"]["code"] == "internal_error" and "nothing" not in r.text
