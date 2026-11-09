"""People says when the user last pressed Find matches. Invented data."""

import pytest
from fastapi.testclient import TestClient

from tests.api.test_parties_api import ok


def checked(client: TestClient) -> str | None:
    return ok(client.get("/api/parties/offers/checked"))["last_checked"]


def test_it_is_not_known_before_the_first_search(client: TestClient) -> None:
    assert checked(client) is None


def test_pressing_find_matches_records_when_even_with_nothing_found(client: TestClient) -> None:
    stamp = ok(client.post("/api/parties/offers/checked"))["last_checked"]
    assert stamp.startswith("20") and "T" in stamp
    assert checked(client) == stamp


def test_each_search_moves_it_forward(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    times = iter(["2026-10-26T09:00:00+00:00", "2026-10-27T09:00:00+00:00"])
    monkeypatch.setattr("app.repo.parties.utc_now", lambda: next(times))
    client.post("/api/parties/offers/checked")
    assert checked(client) == "2026-10-26T09:00:00+00:00"
    client.post("/api/parties/offers/checked")
    assert checked(client) == "2026-10-27T09:00:00+00:00"


def test_reading_the_offers_does_not_move_it(client: TestClient) -> None:
    client.post("/api/parties/offers/checked")
    first = checked(client)
    ok(client.get("/api/parties/same-business"))
    ok(client.get("/api/parties/similar-names"))
    assert checked(client) == first
