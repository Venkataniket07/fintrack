"""The built UI is served by the API on one port. Files here are invented stand-ins for an Angular build."""

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app
from tests.api.conftest import BASE

INDEX = "<!doctype html><title>FinTrack</title><app-root></app-root>"


@pytest.fixture
def ui(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "browser"
    root.mkdir()
    (root / "index.html").write_text(INDEX, encoding="utf-8")
    (root / "main-ABC123.js").write_text("console.log(1)", encoding="utf-8")
    (root / "favicon.ico").write_bytes(b"\x00\x00\x01\x00")
    (tmp_path / "secret.txt").write_text("outside the build", encoding="utf-8")
    monkeypatch.setattr(config, "UI_DIR", root)
    return root


@pytest.fixture
def web(db: sqlite3.Connection) -> TestClient:
    return TestClient(app, base_url=BASE)  # no session: the page is the login shell; db keeps it off the real file


def test_root_serves_the_page(ui: Path, web: TestClient) -> None:
    r = web.get("/")
    assert r.status_code == 200
    assert r.text == INDEX
    assert r.headers["content-type"].startswith("text/html")
    assert r.headers["cache-control"] == "no-cache"  # a new build is picked up on the next load


def test_assets_are_served_with_their_type(ui: Path, web: TestClient) -> None:
    r = web.get("/main-ABC123.js")
    assert r.status_code == 200
    assert r.text == "console.log(1)"
    assert "javascript" in r.headers["content-type"]
    assert web.get("/favicon.ico").status_code == 200


def test_a_client_route_gets_the_page_on_reload(ui: Path, web: TestClient) -> None:
    for path in ("/transfers", "/transactions/12", "/imports"):
        r = web.get(path)
        assert r.status_code == 200
        assert r.text == INDEX


def test_a_missing_file_is_not_the_page(ui: Path, web: TestClient) -> None:
    assert web.get("/main-GONE.js").status_code == 404


def test_the_api_still_answers_and_stays_guarded(ui: Path, web: TestClient) -> None:
    assert web.get("/api/health").json()["status"] == "ok"
    assert web.get("/api/reports/summary").status_code == 401


def test_an_unknown_api_path_is_json_404_not_the_page(ui: Path, web: TestClient) -> None:
    r = web.get("/api/nope")
    assert r.status_code == 404
    assert r.json() == {"detail": {"code": "not_found", "message": "Not found"}}
    assert web.get("/api").status_code == 404


def test_the_host_check_covers_the_page(ui: Path) -> None:
    r = TestClient(app, base_url="http://evil.example").get("/")
    assert r.status_code == 400


@pytest.mark.parametrize("path", ["/..%2fsecret.txt", "/%2e%2e/secret.txt", "/..%5csecret.txt", "/a%00b"])
def test_it_never_serves_outside_the_build(ui: Path, web: TestClient, path: str) -> None:
    r = web.get(path)
    assert "outside the build" not in r.text
    assert r.status_code in (200, 404)  # the page for a route-like path, or not found


def test_without_a_build_it_says_how_to_make_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, web: TestClient) -> None:
    monkeypatch.setattr(config, "UI_DIR", tmp_path / "missing")
    r = web.get("/")
    assert r.status_code == 404
    assert "tasks.ps1 run" in r.json()["detail"]["message"]
    assert web.get("/api/health").status_code == 200  # the API does not depend on the build


def test_the_page_route_is_not_in_the_api_schema(ui: Path) -> None:
    assert "/{path}" not in app.openapi()["paths"]
    assert all(p.startswith("/api") for p in app.openapi()["paths"])
