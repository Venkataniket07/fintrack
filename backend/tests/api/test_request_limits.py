"""Request fields have a size: a refusal (422) before any work, never a long read of the database. Invented data."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api.deps import MAX_IDS


def refused(r: Any) -> bool:
    return r.status_code == 422


def test_link_save_takes_at_most_max_ids_rows(client: TestClient) -> None:
    body = {"person_id": 1, "txn_ids": list(range(1, MAX_IDS + 2))}
    assert refused(client.post("/api/people/links", json=body))


def test_link_save_at_the_limit_is_not_a_validation_error(client: TestClient) -> None:
    body = {"person_id": 1, "txn_ids": list(range(1, MAX_IDS + 1))}
    assert not refused(client.post("/api/people/links", json=body))


@pytest.mark.parametrize("field", ["transaction_ids", "hand_set_ids"])
def test_apply_takes_at_most_max_ids_rows(client: TestClient, field: str) -> None:
    body = {"category_key": "food", field: list(range(1, MAX_IDS + 2))}
    assert refused(client.post("/api/transactions/1/similar/apply", json=body))


def test_undo_takes_at_most_max_ids_rows(client: TestClient) -> None:
    rows = [{"id": i, "value": None, "source": "none"} for i in range(1, MAX_IDS + 2)]
    assert refused(client.post("/api/transactions/similar/undo", json={"category_key": "food", "rows": rows}))


def test_link_rows_takes_at_most_a_hundred_payees(client: TestClient) -> None:
    assert refused(client.get("/api/people/link-rows?" + "&".join(f"payee={i}" for i in range(1, 102))))
    assert not refused(client.get("/api/people/link-rows?" + "&".join(f"payee={i}" for i in range(1, 101))))


@pytest.mark.parametrize("field,limit", [("name", 100), ("bank", 100), ("account_no_masked", 40)])
def test_an_account_field_has_a_length(client: TestClient, field: str, limit: int) -> None:
    ok = {"kind": "savings", "name": "Test Account", "bank": "HDFC", "account_no_masked": "XXXX1234"}
    assert client.post("/api/accounts", json={**ok, field: "x" * limit}).status_code == 201
    assert refused(client.post("/api/accounts", json={**ok, field: "x" * (limit + 1)}))


def test_an_account_patch_has_the_same_lengths(client: TestClient) -> None:
    made = client.post("/api/accounts", json={"kind": "savings", "name": "Test Account"}).json()
    assert refused(client.patch(f"/api/accounts/{made['id']}", json={"name": "x" * 101}))
    assert refused(client.patch(f"/api/accounts/{made['id']}", json={"account_no_masked": "x" * 41}))


@pytest.mark.parametrize("path,field", [("/api/people", "name")])
def test_a_name_far_past_the_hundred_is_refused_before_the_service(client: TestClient, path: str, field: str) -> None:
    assert refused(client.post(path, json={field: "x" * 1001}))


def test_a_name_just_past_the_hundred_keeps_its_own_message(client: TestClient) -> None:
    r = client.post("/api/people", json={"name": "x" * 101})
    assert r.status_code == 400  # the service's refusal, with its text, as before


def test_a_rename_far_past_the_hundred_is_refused(client: TestClient) -> None:
    assert refused(client.patch("/api/parties/1", json={"name": "x" * 1001}))


def test_a_note_and_a_category_key_have_lengths(client: TestClient) -> None:
    assert refused(client.patch("/api/transactions/1", json={"note": "x" * 5001}))
    assert refused(client.patch("/api/transactions/1", json={"category_key": "x" * 101}))


@pytest.mark.parametrize("path,body", [
    ("/api/auth/login", {"password": "x" * 1001}),
    ("/api/auth/setup", {"password": "x" * 1001}),
])
def test_a_password_has_a_length(anon: TestClient, path: str, body: dict[str, str]) -> None:
    assert refused(anon.post(path, json=body))
