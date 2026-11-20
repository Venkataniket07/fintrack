"""`GET /api/settings/password` says when the app password was last set, for the Settings row. It never returns the
password or its hash. All data is invented."""

import sqlite3

from fastapi.testclient import TestClient

import pytest

from tests.api.conftest import PASSWORD
from tests.api.test_auth_api import Clock, clock  # noqa: F401  # pyright: ignore[reportUnusedImport]  (clock is a fixture)

URL = "/api/settings/password"


def test_it_needs_a_login(anon: TestClient) -> None:
    assert anon.get(URL).status_code == 401


@pytest.mark.usefixtures("clock")
def test_it_says_when_the_password_was_set(client: TestClient) -> None:
    assert client.get(URL).json() == {"changed_at": "2026-01-01T09:00:00+00:00"}


def test_a_change_moves_the_date(clock: Clock, client: TestClient) -> None:
    clock.advance(300)
    r = client.post("/api/auth/password", json={"current": PASSWORD, "new": "another long phrase"})
    assert r.status_code == 204, r.text
    assert client.get(URL).json() == {"changed_at": "2026-01-01T09:05:00+00:00"}


def test_a_refused_change_leaves_it(clock: Clock, client: TestClient) -> None:
    clock.advance(300)
    r = client.post("/api/auth/password", json={"current": "not the password", "new": "another long phrase"})
    assert r.status_code == 403
    assert client.get(URL).json() == {"changed_at": "2026-01-01T09:00:00+00:00"}


def test_nothing_secret_is_in_the_answer(client: TestClient, db: sqlite3.Connection) -> None:
    h = db.execute("SELECT scrypt_hash FROM app_auth").fetchone()[0]
    body = client.get(URL).text
    assert h not in body and PASSWORD not in body
    assert set(client.get(URL).json()) == {"changed_at"}
