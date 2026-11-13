import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.repo.db import latest_version
from app.version import VERSION
from tests.api.conftest import BASE


@pytest.mark.usefixtures("db")
def test_health():
    r = TestClient(app, base_url=BASE).get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "schema": latest_version(), "version": VERSION}


def test_binds_loopback_only():
    assert config.HOST == "127.0.0.1"


def test_startup_builds_the_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "startup.db"
    monkeypatch.setattr(config, "DB_URL", f"sqlite:///{path.as_posix()}")
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")
    with TestClient(app):  # the context manager runs the lifespan
        pass
    conn = sqlite3.connect(path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == latest_version()
    conn.close()


def test_startup_removes_unfinished_uploads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "DB_URL", f"sqlite:///{(tmp_path / 'startup.db').as_posix()}")
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    done, part = "a" * 64, f"{'b' * 64}.0a1b2c3d.part"
    (uploads / done).write_bytes(b"kept")
    (uploads / part).write_bytes(b"half")
    monkeypatch.setattr(config, "UPLOADS_DIR", uploads)
    with TestClient(app):
        pass
    assert [p.name for p in uploads.iterdir()] == [done]
