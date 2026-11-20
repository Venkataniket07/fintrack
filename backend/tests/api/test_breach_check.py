"""A new password is also looked up online. The fetch is replaced: no test reaches the service. All data is invented."""

import hashlib
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import breach_online, config
from tests.api.conftest import PASSWORD

GOOD = "violet harbour ledger 91"


def digest(p: str) -> str:
    return hashlib.sha1(p.encode()).hexdigest().upper()


@pytest.fixture
def service(monkeypatch: pytest.MonkeyPatch):
    """The online service knows `listed` (password -> count); `asked` records every prefix sent."""
    listed: dict[str, int] = {}
    asked: list[str] = []

    def fetch(prefix: str) -> str:
        asked.append(prefix)
        rows = [f"{digest(p)[5:]}:{n}" for p, n in listed.items() if digest(p).startswith(prefix)]
        return "\r\n".join(rows + ["0" * 35 + ":0"]) + "\r\n"

    monkeypatch.setattr(config, "BREACH_CHECK", "auto")
    monkeypatch.setattr(breach_online, "_fetch", fetch)
    return type("Service", (), {"listed": listed, "asked": asked})


def test_setup_refuses_a_password_found_online_and_says_how_often(anon: TestClient, db: sqlite3.Connection,
                                                                 service) -> None:
    service.listed[GOOD] = 4821
    r = anon.post("/api/auth/setup", json={"password": GOOD})
    assert r.status_code == 400
    assert r.json()["detail"]["message"] == "That password has appeared 4,821 times in known data breaches. Choose a different one."
    assert db.execute("SELECT count(*) FROM app_auth").fetchone()[0] == 0


def test_a_single_sighting_reads_naturally(anon: TestClient, service) -> None:
    service.listed[GOOD] = 1
    r = anon.post("/api/auth/setup", json={"password": GOOD})
    assert "appeared once in known" in r.json()["detail"]["message"]


def test_a_password_not_found_online_is_accepted(anon: TestClient, service) -> None:
    assert anon.post("/api/auth/setup", json={"password": GOOD}).status_code == 200
    assert service.asked == [digest(GOOD)[:5]]


def test_a_password_the_local_list_refuses_never_goes_online(anon: TestClient, service) -> None:
    r = anon.post("/api/auth/setup", json={"password": "password1234"})
    assert r.status_code == 400 and "too easy to guess" in r.json()["detail"]["message"]
    r = anon.post("/api/auth/setup", json={"password": "short"})
    assert r.status_code == 400
    assert service.asked == []


def test_when_the_service_cannot_be_reached_the_local_rules_decide(anon: TestClient, monkeypatch: pytest.MonkeyPatch,
                                                                  service) -> None:
    def down(prefix: str) -> str:
        raise OSError("offline")

    monkeypatch.setattr(breach_online, "_fetch", down)
    assert anon.post("/api/auth/setup", json={"password": GOOD}).status_code == 200


def test_a_change_to_a_password_found_online_is_refused_and_the_old_one_still_works(client: TestClient,
                                                                                    service) -> None:
    service.listed[GOOD] = 12
    r = client.post("/api/auth/password", json={"current": PASSWORD, "new": GOOD})
    assert r.status_code == 400 and "12 times" in r.json()["detail"]["message"]
    assert client.post("/api/auth/login", json={"password": PASSWORD}).status_code == 200


def test_the_password_itself_is_never_sent(anon: TestClient, service) -> None:
    anon.post("/api/auth/setup", json={"password": GOOD})
    assert all(len(p) == 5 and p in digest(GOOD) for p in service.asked)
