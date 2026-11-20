"""Every refusal the API sends has `detail` = {"code", "message"}, whichever router raised it. Invented data."""

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from tests.api.conftest import PASSWORD


def _envelope(r: Response) -> dict[str, object]:
    detail = r.json()["detail"]
    assert isinstance(detail, dict), detail
    assert isinstance(detail["code"], str) and detail["code"]
    assert isinstance(detail["message"], str) and detail["message"]
    return detail


def test_a_plain_refusal_from_accounts_keeps_its_sentence_under_a_code(client: TestClient) -> None:
    r = client.patch("/api/accounts/999", json={"name": "Main"})
    assert r.status_code == 404
    d = _envelope(r)
    assert d["code"] == "not_found"
    assert "999" in str(d["message"]) or "not" in str(d["message"]).lower()


def test_a_refusal_the_router_made_with_a_string_is_wrapped_too(client: TestClient) -> None:
    r = client.patch("/api/accounts/1", json={"name": None})
    assert r.status_code == 400
    d = _envelope(r)
    assert d == {"code": "bad_request", "message": "name must not be blank"}


def test_no_session_is_401_with_the_login_sentence(anon: TestClient) -> None:
    r = anon.get("/api/accounts")
    assert r.status_code == 401
    assert _envelope(r) == {"code": "unauthorized", "message": "Log in to continue."}


def test_a_wrong_password_is_wrapped_and_keeps_its_status(client: TestClient) -> None:
    c = TestClient(client.app, base_url="http://127.0.0.1")
    r = c.post("/api/auth/login", json={"password": PASSWORD + "-wrong"})
    assert r.status_code in (401, 403)
    _envelope(r)


def test_the_lockout_keeps_its_retry_header(client: TestClient) -> None:
    c = TestClient(client.app, base_url="http://127.0.0.1")
    last = None
    for _ in range(12):
        last = c.post("/api/auth/login", json={"password": PASSWORD + "-wrong"})
        if last.status_code == 429:
            break
    assert last is not None and last.status_code == 429
    assert int(last.headers["retry-after"]) > 0
    assert _envelope(last)["code"] == "too_many_attempts"


def test_an_unknown_path_and_a_wrong_method_are_wrapped(client: TestClient) -> None:
    r = client.get("/api/nothing-here")
    assert r.status_code == 404
    assert _envelope(r)["code"] == "not_found"
    r = client.delete("/api/health")
    assert r.status_code == 405
    assert _envelope(r)["code"] == "method_not_allowed"


@pytest.mark.parametrize("path", ["/api/accounts"])
def test_a_request_that_does_not_validate_is_422_with_the_fields_that_failed(client: TestClient, path: str) -> None:
    r = client.post(path, json={})
    assert r.status_code == 422
    d = _envelope(r)
    assert d["code"] == "invalid_request"
    errors = d["errors"]
    assert isinstance(errors, list) and errors
    assert set(errors[0]) == {"loc", "msg", "type"}


def test_a_preview_with_no_file_is_the_same_422(client: TestClient) -> None:
    r = client.post("/api/imports/preview", data={})
    assert r.status_code == 422
    assert _envelope(r)["code"] == "invalid_request"


def test_a_refusal_that_already_has_its_own_code_keeps_it(client: TestClient) -> None:
    r = client.get("/api/imports/999999/undo-preview")
    assert r.status_code == 404
    assert _envelope(r)["code"] == "import_not_found"
