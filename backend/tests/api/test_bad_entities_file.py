"""A mistake in entities.yaml does not stop the app: it starts, runs without the list and logs why. Invented data."""

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import entities
from app.main import app
from tests.api.conftest import BASE

BAD = "entities:\n  - {key: shopone, name: Shop One, type: merchant, vpa_patterns: [abc*]}\n"


@pytest.fixture
def rules(db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "entities.yaml"
    monkeypatch.setattr(entities, "ENTITIES_FILE", path)
    monkeypatch.setattr(entities, "_active", None)
    monkeypatch.setattr(entities, "_problem", None)
    return path


def test_the_app_starts_with_a_bad_file_and_says_why_in_the_log(rules: Path, caplog: pytest.LogCaptureFixture) -> None:
    rules.write_text(BAD, encoding="utf-8")
    with caplog.at_level("WARNING"), TestClient(app, base_url=BASE) as c:
        assert c.get("/api/health").json() == {"status": "ok"}
    assert "entities.yaml has a problem on line 2" in caplog.text
    assert entities.active_entities().items == ()


def test_the_app_starts_with_no_file_at_all(rules: Path) -> None:
    with TestClient(app, base_url=BASE) as c:
        assert c.get("/api/health").status_code == 200
