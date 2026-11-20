"""The session limits on the Settings page: saved in the database, in force on the next request, and applied to
logins that are already open. All data is invented."""

import sqlite3
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from app import config
from tests.api.test_auth_api import Clock, clock, login, new_client, status  # noqa: F401  # pyright: ignore[reportUnusedImport]  (clock is a fixture)

MINUTE, HOUR = 60, 3600
URL = "/api/settings/session"


def put(c: TestClient, idle: int, limit: int) -> Response:
    return c.put(URL, json={"idle_seconds": idle, "max_seconds": limit})


def test_it_needs_a_login(anon: TestClient) -> None:
    assert anon.get(URL).status_code == 401
    assert put(anon, 5 * MINUTE, 2 * HOUR).status_code == 401


def test_it_gives_the_limits_in_force_with_their_bounds_and_the_defaults(client: TestClient) -> None:
    r = client.get(URL)
    assert r.status_code == 200
    assert r.json() == {
        "idle_seconds": config.SESSION_IDLE_SECONDS,
        "max_seconds": config.SESSION_MAX_SECONDS,
        "idle_min": 2 * MINUTE,
        "idle_max": HOUR,
        "max_min": HOUR,
        "max_max": 24 * HOUR,
        "idle_default": config.SESSION_IDLE_SECONDS,
        "max_default": config.SESSION_MAX_SECONDS,
    }


def test_saving_changes_what_is_in_force_and_what_status_says(client: TestClient) -> None:
    r = put(client, 5 * MINUTE, 3 * HOUR)
    assert r.status_code == 200
    assert (r.json()["idle_seconds"], r.json()["max_seconds"]) == (5 * MINUTE, 3 * HOUR)
    assert client.get(URL).json()["idle_seconds"] == 5 * MINUTE
    left = status(client)
    assert left["idle_limit_seconds"] == 5 * MINUTE
    assert left["session_seconds_left"] <= 3 * HOUR


def test_the_values_are_kept_in_the_database(client: TestClient, db: sqlite3.Connection) -> None:
    put(client, 5 * MINUTE, 3 * HOUR)
    assert dict(db.execute("SELECT key, value FROM app_setting")) == {
        "session_idle_seconds": 5 * MINUTE,
        "session_max_seconds": 3 * HOUR,
    }


def test_they_survive_a_restart(client: TestClient) -> None:
    put(client, 5 * MINUTE, 3 * HOUR)
    with new_client() as restarted:  # the context manager runs the startup again
        assert login(restarted).json()["idle_limit_seconds"] == 5 * MINUTE


def test_a_new_login_starts_with_the_saved_limits(client: TestClient) -> None:
    put(client, 5 * MINUTE, 3 * HOUR)
    body = login(new_client()).json()
    assert (body["idle_limit_seconds"], body["idle_seconds_left"], body["session_seconds_left"]) == (
        5 * MINUTE,
        5 * MINUTE,
        3 * HOUR,
    )


@pytest.mark.parametrize(
    "idle, limit, word",
    [
        (2 * MINUTE - 1, 12 * HOUR, "idle"),
        (HOUR + 1, 12 * HOUR, "idle"),
        (0, 12 * HOUR, "idle"),
        (-5, 12 * HOUR, "idle"),
        (10 * MINUTE, HOUR - 1, "absolute"),
        (10 * MINUTE, 24 * HOUR + 1, "absolute"),
    ],
)
def test_a_value_out_of_range_is_refused_and_nothing_is_saved(
    client: TestClient, db: sqlite3.Connection, idle: int, limit: int, word: str
) -> None:
    r = put(client, idle, limit)
    assert r.status_code == 400 and word in r.json()["detail"]["message"]
    assert db.execute("SELECT count(*) FROM app_setting").fetchone()[0] == 0
    assert client.get(URL).json()["idle_seconds"] == config.SESSION_IDLE_SECONDS


@pytest.mark.parametrize(
    "body",
    [
        {"idle_seconds": "ten", "max_seconds": 7200},
        {"idle_seconds": 600},
        {"idle_seconds": 600, "max_seconds": 7200, "x": 1},
    ],
)
def test_a_body_of_the_wrong_shape_is_refused(client: TestClient, body: dict[str, Any]) -> None:
    assert client.put(URL, json=body).status_code == 422


def test_a_lower_idle_limit_applies_to_the_open_login(clock: Clock, client: TestClient) -> None:  # noqa: F811
    put(client, 2 * MINUTE, config.SESSION_MAX_SECONDS)
    clock.advance(3 * MINUTE)
    assert client.get("/api/accounts").status_code == 401


def test_a_higher_idle_limit_keeps_a_login_that_would_have_idled_out(clock: Clock, client: TestClient) -> None:  # noqa: F811
    put(client, 30 * MINUTE, config.SESSION_MAX_SECONDS)
    clock.advance(config.SESSION_IDLE_SECONDS + MINUTE)  # past the default idle limit
    assert client.get("/api/accounts").status_code == 200


def test_a_lower_absolute_limit_ends_an_older_login(clock: Clock, client: TestClient) -> None:  # noqa: F811
    put(client, HOUR, HOUR)
    clock.advance(30 * MINUTE)
    assert client.get("/api/accounts").status_code == 200
    clock.advance(31 * MINUTE)  # an hour and a minute since the login, though only 31 minutes since the last request
    assert client.get("/api/accounts").status_code == 401


def test_a_higher_absolute_limit_lengthens_an_open_login(clock: Clock, client: TestClient) -> None:  # noqa: F811
    put(client, HOUR, 24 * HOUR)
    clock.advance(30)  # inside the minute, so the session is not touched and the time left just falls
    assert status(client)["session_seconds_left"] == 24 * HOUR - 30
