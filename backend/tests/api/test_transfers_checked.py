"""The Transfers page says when transfers were last searched for, and names each leg's account by bank and the last
four digits of its number. Invented data."""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from tests.api.test_transfers_api import Pair, listing, own_name, post, suggested


@pytest.fixture
def pair(db: sqlite3.Connection) -> Pair:
    return Pair(db)


def test_it_is_not_known_before_the_first_search(client: TestClient) -> None:
    assert listing(client)["last_checked"] is None


def test_a_search_records_when_it_ran_even_when_it_found_nothing(client: TestClient) -> None:
    assert post(client, "/match").json() == {"suggested": 0, "sweeps": 0, "cash": 0}
    stamp = listing(client)["last_checked"]
    assert stamp is not None and stamp.startswith("20") and "T" in stamp


def test_each_search_moves_it_forward(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    times = iter(["2026-10-26T09:00:00+00:00", "2026-10-27T09:00:00+00:00"])
    monkeypatch.setattr("app.repo.transfers.utc_now", lambda: next(times))
    post(client, "/match")
    assert listing(client)["last_checked"] == "2026-10-26T09:00:00+00:00"
    post(client, "/match")
    assert listing(client)["last_checked"] == "2026-10-27T09:00:00+00:00"


def test_listing_does_not_change_it(client: TestClient) -> None:
    post(client, "/match")
    first = listing(client)["last_checked"]
    listing(client)
    assert listing(client)["last_checked"] == first


def test_a_leg_names_its_bank_and_the_last_four_digits(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    suggested(db, pair)
    link = listing(client)["items"][0]
    assert (link["debit"]["bank"], link["debit"]["last4"]) == ("hdfc", "0001")
    assert link["credit"]["bank"] == "indian_bank"
    assert len(link["credit"]["last4"]) == 4


def test_an_account_with_no_number_has_none(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    db.execute("UPDATE account SET account_no_masked = NULL, bank = NULL WHERE id = ?", (pair.sav,))
    suggested(db, pair)
    d = listing(client)["items"][0]["debit"]
    assert d["bank"] is None and d["last4"] is None


def test_the_check_is_never_a_confirmation(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    own_name(db)
    post(client, "/match")
    assert listing(client)["counts"]["confirmed"] == 0
