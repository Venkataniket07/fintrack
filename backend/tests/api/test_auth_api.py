"""/api/auth and the session guard on every other route. All data is invented."""

import hashlib
import logging
import re
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from app import config
from app.main import app
from app.services import auth
from tests.api.conftest import BASE, PASSWORD

OPEN = {"/api/health", "/api/auth/status", "/api/auth/setup", "/api/auth/login", "/api/auth/logout",
        "/api/auth/recovery/use"}
OTHER = "another-pass-phrase-2"
FRESH = {
    "idle_seconds_left": config.SESSION_IDLE_SECONDS,
    "session_seconds_left": config.SESSION_MAX_SECONDS,
    "idle_limit_seconds": config.SESSION_IDLE_SECONDS,
}


class Clock:
    """Stands in for auth.clock, so expiry and lockout tests need no sleeping."""

    def __init__(self) -> None:
        self.now = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: int) -> None:
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    """Request it before `client` so the session is created on this clock."""
    c = Clock()
    monkeypatch.setattr(auth, "clock", c)
    return c


def new_client() -> TestClient:
    return TestClient(app, base_url=BASE)


def login(c: TestClient, password: str = PASSWORD) -> Response:
    return c.post("/api/auth/login", json={"password": password})


def status(c: TestClient) -> dict[str, Any]:
    r = c.get("/api/auth/status")
    assert r.status_code == 200
    return r.json()


def token(c: TestClient) -> str:
    t = c.cookies.get(config.SESSION_COOKIE)
    assert t
    return t


def with_cookie(value: str) -> TestClient:
    c = new_client()
    c.cookies.set(config.SESSION_COOKIE, value, domain="127.0.0.1", path="/api")
    return c


def failures(db: sqlite3.Connection) -> int:
    return db.execute("SELECT failed_count FROM app_auth").fetchone()[0]


def api_routes() -> list[tuple[str, str]]:
    """(method, path) of every API route, read from the OpenAPI schema: FastAPI keeps included routers
    nested, so app.routes alone misses them."""
    paths: dict[str, dict[str, object]] = app.openapi()["paths"]
    return [(m.upper(), p) for p, ops in paths.items() for m in ops]


def test_first_run_has_no_password(anon: TestClient) -> None:
    assert status(anon) == {"password_set": False, "logged_in": False}
    assert login(anon).status_code == 409


def test_setup_sets_the_password_and_logs_in(anon: TestClient) -> None:
    r = anon.post("/api/auth/setup", json={"password": PASSWORD})
    assert (r.status_code, r.json()) == (200, {"password_set": True, "logged_in": True, **FRESH})
    cookie = r.headers["set-cookie"].lower()
    assert all(flag in cookie for flag in ("httponly", "samesite=strict", "path=/api"))
    assert "max-age" not in cookie and "expires" not in cookie  # it also ends when the browser closes
    assert anon.get("/api/accounts").status_code == 200


@pytest.mark.usefixtures("client")
def test_setup_works_only_once() -> None:
    other = new_client()
    assert other.post("/api/auth/setup", json={"password": OTHER}).status_code == 409
    assert login(other, OTHER).status_code == 401
    assert login(other).status_code == 200


@pytest.mark.parametrize("password", ["", "seven77", "eleven-1111", "x" * 257])
def test_setup_refuses_a_bad_length(anon: TestClient, db: sqlite3.Connection, password: str) -> None:
    r = anon.post("/api/auth/setup", json={"password": password})
    assert r.status_code == 400 and "12 to 256 characters" in r.json()["detail"]["message"]
    assert status(anon)["password_set"] is False
    assert db.execute("SELECT count(*) FROM app_auth").fetchone()[0] == 0


@pytest.mark.parametrize("password", ["password1234", "Correct Horse Battery Staple", "aaaaaaaaaaaaaaaa"])
def test_setup_refuses_a_password_that_is_easy_to_guess(anon: TestClient, db: sqlite3.Connection,
                                                        password: str) -> None:
    r = anon.post("/api/auth/setup", json={"password": password})
    assert r.status_code == 400 and r.json()["detail"]["message"] == auth.WEAK_MESSAGE
    assert db.execute("SELECT count(*) FROM app_auth").fetchone()[0] == 0


def test_a_change_to_a_weak_or_short_password_is_refused_and_the_old_one_still_works(client: TestClient) -> None:
    for new in ("password1234", "short-1234"):
        r = client.post("/api/auth/password", json={"current": PASSWORD, "new": new})
        assert r.status_code == 400
    assert login(new_client()).status_code == 200


def test_a_password_set_under_the_old_eight_character_rule_still_logs_in(
        anon: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    with monkeypatch.context() as old_rule:
        old_rule.setattr(auth, "MIN_LENGTH", 8)
        assert anon.post("/api/auth/setup", json={"password": "kestrel-9"}).status_code == 200
    assert login(new_client(), "kestrel-9").status_code == 200


@pytest.mark.usefixtures("client")
def test_login_right_and_wrong() -> None:
    other = new_client()
    r = login(other, OTHER)
    assert r.status_code == 401 and r.json()["detail"]["message"] == "Wrong password."
    assert status(other) == {"password_set": True, "logged_in": False}
    assert login(other).status_code == 200
    assert status(other)["logged_in"] is True
    assert other.get("/api/accounts").status_code == 200


def test_logout_ends_the_session(client: TestClient, db: sqlite3.Connection) -> None:
    old = token(client)
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/accounts").status_code == 401
    assert db.execute("SELECT count(*) FROM session").fetchone()[0] == 0
    assert with_cookie(old).get("/api/accounts").status_code == 401  # a copied cookie is dead too
    assert new_client().post("/api/auth/logout").status_code == 204  # harmless without a session


def test_the_session_token_is_stored_only_as_a_hash(client: TestClient, db: sqlite3.Connection) -> None:
    assert db.execute("SELECT token_hash FROM session").fetchall() == [
        (hashlib.sha256(token(client).encode()).hexdigest(),)]


@pytest.mark.usefixtures("client")
def test_a_made_up_cookie_is_refused() -> None:
    assert with_cookie("not-a-session").get("/api/accounts").status_code == 401


def test_every_api_route_needs_a_session(anon: TestClient) -> None:
    guarded = [(m, p) for m, p in api_routes() if p not in OPEN]
    assert ("POST", "/api/auth/password") in guarded and ("GET", "/api/accounts") in guarded
    for method, path in guarded:
        r = anon.request(method, re.sub(r"\{\w+\}", "1", path))
        assert r.status_code == 401, (method, path, r.status_code)


def test_only_health_and_login_routes_are_open() -> None:
    paths = {p for _, p in api_routes()}
    assert OPEN <= paths
    assert all(p.startswith("/api/") for p in paths)


@pytest.mark.usefixtures("db")
def test_a_foreign_host_is_refused() -> None:
    assert TestClient(app, base_url="http://evil.example").get("/api/health").status_code == 400
    assert TestClient(app, base_url="http://localhost:4300").get("/api/health").status_code == 200


def test_the_wait_doubles_up_to_the_cap() -> None:
    assert [auth.lock_seconds(n) for n in (0, 4, 5, 6, 7, 9, 10, 50)] == [0, 0, 30, 60, 120, 480, 900, 900]


@pytest.mark.usefixtures("clock", "client")
def test_failed_logins_lock_with_a_doubling_wait(clock: Clock) -> None:
    other = new_client()
    for _ in range(4):
        r = login(other, OTHER)
        assert r.status_code == 401 and "retry-after" not in r.headers
    r = login(other, OTHER)
    assert (r.status_code, r.headers["retry-after"]) == (401, "30")
    assert "30 seconds" in r.json()["detail"]["message"]
    r = login(other)  # even the right password waits
    assert (r.status_code, r.headers["retry-after"]) == (429, "30")
    clock.advance(29)
    assert login(other).headers["retry-after"] == "1"
    clock.advance(1)
    r = login(other, OTHER)
    assert (r.status_code, r.headers["retry-after"]) == (401, "60")
    clock.advance(60)
    assert login(other).status_code == 200
    r = login(other, OTHER)  # the good login reset the count
    assert r.status_code == 401 and "retry-after" not in r.headers


@pytest.mark.usefixtures("clock", "client")
def test_the_wait_survives_a_restart(db: sqlite3.Connection) -> None:
    for _ in range(5):
        login(new_client(), OTHER)
    assert db.execute("SELECT failed_count, locked_until FROM app_auth").fetchone() == (
        5, "2026-01-01T09:00:30+00:00")
    with new_client() as restarted:  # the context manager runs the startup again
        assert login(restarted).status_code == 429


def test_an_idle_session_expires(clock: Clock, client: TestClient) -> None:
    almost = config.SESSION_IDLE_SECONDS - 60
    clock.advance(almost)
    assert client.get("/api/accounts").status_code == 200
    clock.advance(almost)  # a minute short of the limit since the last request, nearly twice that since login
    assert client.get("/api/accounts").status_code == 200
    clock.advance(config.SESSION_IDLE_SECONDS + 60)
    assert client.get("/api/accounts").status_code == 401
    assert status(client)["logged_in"] is False


def test_a_session_ends_after_the_absolute_limit(clock: Clock, client: TestClient) -> None:
    step = config.SESSION_IDLE_SECONDS - 60  # a request this often keeps it from idling out
    for _ in range(config.SESSION_MAX_SECONDS // step - 1):
        clock.advance(step)
        assert client.get("/api/accounts").status_code == 200
    clock.advance(step)
    assert client.get("/api/accounts").status_code == 401


def test_status_says_how_long_the_session_has_left(clock: Clock, client: TestClient) -> None:
    left = status(client)
    assert (left["idle_seconds_left"], left["session_seconds_left"]) == (config.SESSION_IDLE_SECONDS,
                                                                       config.SESSION_MAX_SECONDS)
    clock.advance(30)  # inside the minute, so the session is not touched and both values fall
    left = status(client)
    assert (left["idle_seconds_left"], left["session_seconds_left"]) == (config.SESSION_IDLE_SECONDS - 30,
                                                                       config.SESSION_MAX_SECONDS - 30)
    clock.advance(31)  # now the request is written as activity: idle starts over, the 12 hours do not
    left = status(client)
    assert (left["idle_seconds_left"], left["session_seconds_left"]) == (config.SESSION_IDLE_SECONDS,
                                                                       config.SESSION_MAX_SECONDS - 61)


def test_login_starts_the_clock_and_status_says_the_idle_limit(client: TestClient) -> None:
    assert login(client).json() == {"password_set": True, "logged_in": True, **FRESH}
    assert status(client)["idle_limit_seconds"] == config.SESSION_IDLE_SECONDS


def test_status_gives_no_times_without_a_live_session(clock: Clock, client: TestClient) -> None:
    clock.advance(config.SESSION_IDLE_SECONDS + 1)
    assert status(client) == {"password_set": True, "logged_in": False}


def test_last_seen_is_written_at_most_once_a_minute(clock: Clock, client: TestClient,
                                                    db: sqlite3.Connection) -> None:
    def seen() -> str:
        return db.execute("SELECT last_seen_at FROM session").fetchone()[0]

    start = seen()
    clock.advance(30)
    client.get("/api/accounts")
    assert seen() == start
    clock.advance(31)
    client.get("/api/accounts")
    assert seen() == "2026-01-01T09:01:01+00:00"


def test_change_needs_the_current_password(client: TestClient, db: sqlite3.Connection) -> None:
    r = client.post("/api/auth/password", json={"current": OTHER, "new": "third-pass-phrase"})
    assert r.status_code == 403  # not 401: the UI sends a 401 to the login screen
    assert failures(db) == 1
    r = client.post("/api/auth/password", json={"current": PASSWORD, "new": "short"})
    assert r.status_code == 400
    assert failures(db) == 1  # a bad new password costs no attempt
    assert login(new_client()).status_code == 200


def test_change_ends_the_other_sessions(client: TestClient) -> None:
    other = new_client()
    assert login(other).status_code == 200
    assert client.post("/api/auth/password", json={"current": PASSWORD, "new": OTHER}).status_code == 204
    assert client.get("/api/accounts").status_code == 200
    assert other.get("/api/accounts").status_code == 401
    assert login(new_client()).status_code == 401
    assert login(new_client(), OTHER).status_code == 200


def test_the_password_is_never_returned_logged_or_stored(anon: TestClient, db: sqlite3.Connection,
                                                         caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    responses = [
        anon.post("/api/auth/setup", json={"password": PASSWORD}),
        anon.post("/api/auth/setup", json={"password": PASSWORD}),
        anon.post("/api/auth/login", json={"pasword": PASSWORD}),  # FastAPI's own 422 would echo the body
        anon.post("/api/auth/login", json={"password": PASSWORD, "extra": OTHER}),
        login(anon, PASSWORD + "x"),
        login(anon),
        anon.post("/api/auth/password", json={"current": PASSWORD, "new": "x"}),
        anon.post("/api/auth/password", json={"current": PASSWORD, "new": OTHER}),
    ]
    assert [r.status_code for r in responses] == [200, 409, 422, 422, 401, 200, 400, 204]
    for r in responses:
        seen = r.text + str(r.headers)
        assert PASSWORD not in seen and OTHER not in seen
    assert PASSWORD not in caplog.text and OTHER not in caplog.text
    dump = "\n".join(db.iterdump())
    assert PASSWORD not in dump and OTHER not in dump
