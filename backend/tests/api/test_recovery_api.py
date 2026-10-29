"""Turning the optional recovery code on and off from Settings. The code is shown once and only its hash is kept.
All data is invented."""

import hashlib
import logging
import re
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import config
from tests.api.conftest import PASSWORD
from tests.api.test_auth_api import OTHER, Clock, clock, failures, new_client  # noqa: F401  (clock is a fixture)

URL = "/api/settings/recovery"
SHAPE = re.compile(r"^[A-HJ-NP-Z2-9]{5}(-[A-HJ-NP-Z2-9]{5}){4}$")  # 5 groups of 5, without I, O, 0 and 1


def turn_on(c: TestClient, password: str = PASSWORD):
    return c.post(URL, json={"password": password})


def stored(db: sqlite3.Connection) -> tuple[str, str, int, int, int, str] | None:
    row = db.execute("SELECT recovery_hash, recovery_salt, recovery_scrypt_n, recovery_scrypt_r, recovery_scrypt_p,"
                     " recovery_created_at FROM app_auth").fetchone()
    return None if row[0] is None else tuple(row)


def test_it_needs_a_login(anon: TestClient) -> None:
    assert anon.get(URL).status_code == 401
    assert anon.post(URL, json={"password": PASSWORD}).status_code == 401
    assert anon.delete(URL).status_code == 401


def test_it_is_off_until_turned_on(client: TestClient) -> None:
    assert client.get(URL).json() == {"on": False, "created_at": None}


@pytest.mark.usefixtures("clock")
def test_turning_it_on_with_the_password_gives_a_code_of_five_groups_of_five(client: TestClient) -> None:
    r = turn_on(client)
    assert r.status_code == 200
    assert SHAPE.match(r.json()["code"])
    assert client.get(URL).json() == {"on": True, "created_at": "2026-01-01T09:00:00+00:00"}


def test_the_code_is_never_stored_only_its_scrypt_hash(client: TestClient, db: sqlite3.Connection) -> None:
    code = turn_on(client).json()["code"]
    digest, salt, n, r, p, _ = stored(db)  # type: ignore[misc]
    plain = code.replace("-", "")
    assert digest == hashlib.scrypt(plain.encode(), salt=bytes.fromhex(salt), n=n, r=r, p=p, maxmem=256 * n * r * p,
                                    dklen=32).hex()
    dump = "\n".join(db.iterdump())
    assert code not in dump and plain not in dump


def test_the_code_is_in_one_answer_only(client: TestClient) -> None:
    code = turn_on(client).json()["code"]
    assert code not in client.get(URL).text


def test_turning_it_on_again_makes_a_new_code_and_the_old_one_stops_working(client: TestClient,
                                                                            db: sqlite3.Connection) -> None:
    first = turn_on(client).json()["code"]
    hash_before = stored(db)[0]  # type: ignore[index]
    second = turn_on(client).json()["code"]
    assert first != second and stored(db)[0] != hash_before  # type: ignore[index]


def test_two_codes_do_not_repeat(client: TestClient) -> None:
    assert len({turn_on(client).json()["code"] for _ in range(5)}) == 5


def test_without_the_password_nothing_is_made_and_the_wrong_one_counts_as_a_failed_login(
    client: TestClient, db: sqlite3.Connection
) -> None:
    r = turn_on(client, OTHER)
    assert r.status_code == 403  # not 401: the page sends a 401 to the login screen
    assert r.json()["detail"] == "Wrong password."
    assert failures(db) == 1 and stored(db) is None
    assert client.post(URL, json={}).status_code == 422
    assert stored(db) is None


@pytest.mark.usefixtures("clock")
def test_the_wrong_password_shares_the_login_lockout(client: TestClient, db: sqlite3.Connection) -> None:
    for _ in range(config.LOGIN_FAILURES_BEFORE_WAIT):
        last = turn_on(client, OTHER)
    assert last.status_code == 403 and last.headers["retry-after"] == str(config.LOGIN_WAIT_FIRST_SECONDS)
    r = turn_on(client)  # even the right one is not checked during the wait
    assert r.status_code == 429 and r.headers["retry-after"] == str(config.LOGIN_WAIT_FIRST_SECONDS)
    assert stored(db) is None
    assert new_client().post("/api/auth/login", json={"password": PASSWORD}).status_code == 429


def test_the_right_password_clears_earlier_failures(client: TestClient, db: sqlite3.Connection) -> None:
    turn_on(client, OTHER)
    assert turn_on(client).status_code == 200
    assert failures(db) == 0


def test_turning_it_off_deletes_the_hash(client: TestClient, db: sqlite3.Connection) -> None:
    turn_on(client)
    assert client.delete(URL).status_code == 204
    assert stored(db) is None
    assert client.get(URL).json() == {"on": False, "created_at": None}
    assert client.delete(URL).status_code == 204  # already off is not an error


def test_the_password_and_the_code_are_not_logged_or_echoed(client: TestClient, db: sqlite3.Connection,
                                                            caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    bad = client.post(URL, json={"password": OTHER, "extra": 1})
    wrong = turn_on(client, OTHER)
    code = turn_on(client).json()["code"]
    assert bad.status_code == 422 and OTHER not in bad.text
    assert OTHER not in wrong.text and PASSWORD not in wrong.text
    assert OTHER not in caplog.text and PASSWORD not in caplog.text and code not in caplog.text
