from fastapi.testclient import TestClient

from app import config
from app.main import app


def test_health():
    r = TestClient(app).get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_binds_loopback_only():
    assert config.HOST == "127.0.0.1"
