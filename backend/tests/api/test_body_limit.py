"""Request size: a body past the limit is refused before anything parses it, and an upload is read only after the
session is checked. Invented data throughout."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from app import config
from app.services import preview


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    preview.forget_all()
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")


def chunks(total: int, size: int = 65_536) -> Iterator[bytes]:
    for _ in range(total // size):
        yield b"x" * size


def test_a_json_body_past_the_limit_is_a_413_and_the_route_never_runs(client: TestClient,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "MAX_BODY_BYTES", 10_000)
    r = client.post("/api/people", json={"name": "x" * 20_000})
    assert r.status_code == 413
    assert r.json()["detail"]["code"] == "body_too_large"
    assert client.get("/api/people").json() == {"items": []}


def test_a_body_with_no_declared_length_is_counted_as_it_arrives(client: TestClient,
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "MAX_BODY_BYTES", 100_000)
    r = client.post("/api/people", content=chunks(1_000_000), headers={"content-type": "application/json"})
    assert r.status_code == 413 and r.json()["detail"]["code"] == "body_too_large"


def test_a_body_inside_the_limit_is_read_as_before(client: TestClient) -> None:
    assert client.post("/api/people", json={"name": "Test Person One"}).status_code == 201


def test_a_get_is_never_limited(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "MAX_BODY_BYTES", 1)
    assert client.get("/api/accounts").status_code == 200


def test_an_upload_past_the_limit_is_refused_before_it_is_parsed(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 100_000)
    parsed: list[str] = []
    real = Request.form

    async def spy(self: Request, *a: object, **k: object):
        parsed.append(self.url.path)
        return await real(self, *a, **k)

    monkeypatch.setattr(Request, "form", spy)
    r = client.post("/api/imports/preview", files={"file": ("a.xlsx", b"x" * 3_000_000)})
    assert r.status_code == 413 and r.json()["detail"]["code"] == "file_too_large"
    assert parsed == []


def test_an_upload_at_the_old_limit_still_reaches_the_service_check(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 1000)
    r = client.post("/api/imports/preview", files={"file": ("a.xlsx", b"x" * 5000)})
    assert r.status_code == 413 and r.json()["detail"]["code"] == "file_too_large"


def test_an_upload_without_a_session_is_a_401_and_its_form_is_never_read(anon: TestClient,
                                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    parsed: list[str] = []
    real = Request.form

    async def spy(self: Request, *a: object, **k: object):
        parsed.append(self.url.path)
        return await real(self, *a, **k)

    monkeypatch.setattr(Request, "form", spy)
    r = anon.post("/api/imports/preview", files={"file": ("a.xlsx", b"x" * 5000)}, data={"bank": "HDFC"})
    assert r.status_code == 401
    assert parsed == []
