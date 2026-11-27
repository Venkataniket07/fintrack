"""A tmp database the API opens too, and clients with and without a session. All data is invented."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.repo.db import connect
from app.services import after_import

BASE = "http://127.0.0.1"  # the Host check refuses TestClient's default "testserver"
PASSWORD = "test-pass-phrase-1"


@pytest.fixture(autouse=True)
def steps_in_the_request(monkeypatch: pytest.MonkeyPatch) -> None:
    """A test reads what a commit leaves behind straight after it; test_after_import_jobs.py turns this off to run the jobs."""
    monkeypatch.setattr(after_import, "INLINE", True)


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sqlite3.Connection]:
    """The test inspects the API's database through this connection."""
    monkeypatch.setattr(config, "DB_URL", f"sqlite:///{(tmp_path / 'api.db').as_posix()}")
    conn = connect()
    yield conn
    conn.close()


@pytest.fixture
def anon(db: sqlite3.Connection) -> TestClient:
    """No session, and no password set yet."""
    return TestClient(app, base_url=BASE)


@pytest.fixture
def client(db: sqlite3.Connection) -> TestClient:
    """Logged in: the app password is set to PASSWORD and the client holds the session cookie."""
    c = TestClient(app, base_url=BASE)
    r = c.post("/api/auth/setup", json={"password": PASSWORD})
    assert r.status_code == 200, r.text
    return c
