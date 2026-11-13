"""Headers the browser acts on, the OpenAPI switch, and the session cookie's attributes. Invented data."""

import base64
import hashlib
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app, docs_urls
from tests.api.conftest import BASE, PASSWORD

SCRIPT = "document.querySelectorAll('link').forEach(function(l){l.media='all'})"
INDEX = (
    "<!doctype html><html><head><style>html{height:100%}</style></head><body><app-root></app-root>"
    f'<script src="main-ABC.js" type="module"></script><script>{SCRIPT}</script></body></html>'
)


@pytest.fixture
def ui(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "browser"
    root.mkdir()
    (root / "index.html").write_text(INDEX, encoding="utf-8")
    (root / "main-ABC.js").write_text("console.log(1)", encoding="utf-8")
    monkeypatch.setattr(config, "UI_DIR", root)
    return root


@pytest.fixture
def web(db: sqlite3.Connection) -> TestClient:
    return TestClient(app, base_url=BASE)


def _csp(r) -> dict[str, list[str]]:
    parts = [p.strip().split() for p in r.headers["content-security-policy"].split(";") if p.strip()]
    return {p[0]: p[1:] for p in parts}


def test_every_api_answer_carries_the_headers(web: TestClient) -> None:
    for r in (web.get("/api/health"), web.get("/api/auth/status"), web.get("/api/reports/summary"), web.get("/api/nope")):
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["referrer-policy"] == "no-referrer"
        assert r.headers["x-frame-options"] == "DENY"
        assert r.headers["cache-control"] == "no-store"
        csp = _csp(r)
        assert csp["default-src"] == ["'none'"]
        assert csp["frame-ancestors"] == ["'none'"]


def test_an_error_answer_has_them_too(web: TestClient) -> None:
    r = web.post("/api/auth/login", json={})
    assert r.status_code == 422
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "no-store"


def test_a_refused_host_has_them_too(db: sqlite3.Connection) -> None:
    r = TestClient(app, base_url="http://evil.example").get("/api/health")
    assert r.status_code == 400
    assert r.headers["x-content-type-options"] == "nosniff"


def test_the_page_allows_its_own_scripts_and_only_those(ui: Path, web: TestClient) -> None:
    r = web.get("/")
    csp = _csp(r)
    digest = base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode()
    assert csp["script-src"] == ["'self'", f"'sha256-{digest}'"]
    assert "'unsafe-eval'" not in r.headers["content-security-policy"]
    assert csp["object-src"] == ["'none'"]
    assert csp["base-uri"] == ["'self'"]
    assert csp["frame-ancestors"] == ["'none'"]
    assert csp["connect-src"] == ["'self'"]
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "no-cache"  # the page still revalidates; it holds no data


def test_the_page_policy_follows_a_new_build(ui: Path, web: TestClient) -> None:
    web.get("/")
    (ui / "index.html").write_text(INDEX.replace(SCRIPT, "var a=2"), encoding="utf-8")
    digest = base64.b64encode(hashlib.sha256(b"var a=2").digest()).decode()
    assert _csp(web.get("/"))["script-src"] == ["'self'", f"'sha256-{digest}'"]


def test_a_client_route_gets_the_same_policy(ui: Path, web: TestClient) -> None:
    assert web.get("/transfers").headers["content-security-policy"] == web.get("/").headers["content-security-policy"]


def test_a_static_file_is_not_cached_forever_by_us_and_is_nosniff(ui: Path, web: TestClient) -> None:
    r = web.get("/main-ABC.js")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "no-store" not in r.headers.get("cache-control", "")


def test_the_docs_are_off_by_default(web: TestClient) -> None:
    assert config.DEBUG is False
    assert web.get("/api/docs").status_code == 404
    assert web.get("/api/openapi.json").status_code == 404
    assert web.get("/api/redoc").status_code == 404


def test_the_docs_switch() -> None:
    assert docs_urls(False) == (None, None)
    assert docs_urls(True) == ("/api/docs", "/api/openapi.json")


def test_health_reads_the_database(web: TestClient) -> None:
    r = web.get("/api/health")
    assert r.status_code == 200
    from app.repo.db import latest_version
    from app.version import VERSION

    assert r.json() == {"status": "ok", "schema": latest_version(), "version": VERSION}


def test_health_says_unavailable_when_the_database_cannot_be_opened(
    web: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(*_a: object, **_k: object) -> sqlite3.Connection:
        raise sqlite3.OperationalError("disk I/O error at C:\\secret\\path.db")

    monkeypatch.setattr("app.main.connect", broken)
    with caplog.at_level("ERROR"):
        r = web.get("/api/health")
    assert r.status_code == 503
    assert r.json() == {"status": "unavailable"}
    assert "secret" not in r.text
    assert "disk I/O error" in caplog.text


def test_the_cookie_is_plain_by_default(web: TestClient) -> None:
    r = web.post("/api/auth/setup", json={"password": PASSWORD})
    cookie = r.headers["set-cookie"].lower()
    assert cookie.startswith(f"{config.SESSION_COOKIE}=")
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/api" in cookie
    assert "secure" not in cookie.replace("samesite", "")


def test_behind_https_the_cookie_is_secure_and_host_locked(db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "COOKIE_SECURE", True)
    c = TestClient(app, base_url="https://127.0.0.1")
    r = c.post("/api/auth/setup", json={"password": PASSWORD})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"__Host-{config.SESSION_COOKIE}=")
    attrs = [a.strip().lower() for a in cookie.split(";")[1:]]
    assert {"httponly", "secure", "samesite=strict", "path=/"} <= set(attrs)
    assert not any(a.startswith("domain") for a in attrs)
    assert c.get("/api/auth/status").json()["logged_in"] is True
    assert c.get("/api/reports/summary").status_code != 401


def test_behind_https_logout_ends_the_session_and_clears_the_same_cookie(
    db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "COOKIE_SECURE", True)
    c = TestClient(app, base_url="https://127.0.0.1")
    c.post("/api/auth/setup", json={"password": PASSWORD})
    r = c.post("/api/auth/logout")
    assert r.status_code == 204
    cleared = r.headers["set-cookie"]
    assert cleared.startswith(f"__Host-{config.SESSION_COOKIE}=")
    assert "secure" in cleared.lower() and "path=/" in cleared.lower()
    assert c.get("/api/auth/status").json()["logged_in"] is False


def test_a_plain_cookie_does_not_log_in_behind_https(db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    plain = TestClient(app, base_url=BASE)
    plain.post("/api/auth/setup", json={"password": PASSWORD})
    value = plain.cookies[config.SESSION_COOKIE]
    monkeypatch.setattr(config, "COOKIE_SECURE", True)
    c = TestClient(app, base_url="https://127.0.0.1")
    c.cookies.set(config.SESSION_COOKIE, value, domain="127.0.0.1", path="/")
    assert c.get("/api/reports/summary").status_code == 401
