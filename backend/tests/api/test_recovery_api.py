"""Turning the optional recovery code on and off from Settings. The code is shown once and only its hash is kept.
All data is invented."""

import hashlib
import logging
import re
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import config
from app.services import auth
from tests.api.conftest import PASSWORD
from tests.api.test_auth_api import OTHER, Clock, clock, failures, new_client  # noqa: F401  # pyright: ignore[reportUnusedImport]  (clock is a fixture)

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
    assert r.json()["detail"]["message"] == "Wrong password."
    assert failures(db) == 1 and stored(db) is None
    assert client.post(URL, json={}).status_code == 422
    assert stored(db) is None


@pytest.mark.usefixtures("clock")
def test_the_wrong_password_shares_the_login_lockout(client: TestClient, db: sqlite3.Connection) -> None:
    *_, last = (turn_on(client, OTHER) for _ in range(config.LOGIN_FAILURES_BEFORE_WAIT))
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


USE = "/api/auth/recovery/use"
NEW = "brand-new-pass-phrase-3"


def use(c: TestClient, code: str, new: str = NEW):
    return c.post(USE, json={"code": code, "new": new})


def password_works(password: str) -> bool:
    return new_client().post("/api/auth/login", json={"password": password}).status_code == 200


@pytest.fixture
def code(client: TestClient) -> str:
    return turn_on(client).json()["code"]


def test_a_right_code_sets_the_new_password_and_ends_every_session(client: TestClient, code: str) -> None:
    other = new_client()
    assert other.post("/api/auth/login", json={"password": PASSWORD}).status_code == 200
    r = use(new_client(), code)
    assert r.status_code == 204 and "set-cookie" not in r.headers  # the person logs in with the new password
    assert client.get("/api/accounts").status_code == 401 and other.get("/api/accounts").status_code == 401
    assert not password_works(PASSWORD) and password_works(NEW)


def test_it_needs_no_login(anon: TestClient, client: TestClient, code: str) -> None:
    assert use(anon, code).status_code == 204


def test_a_code_works_once_only(client: TestClient, code: str, db: sqlite3.Connection) -> None:
    assert use(new_client(), code).status_code == 204
    assert stored(db) is None
    again = use(new_client(), code, "yet-another-pass-phrase")
    assert again.status_code == 401 and again.json()["detail"]["message"].startswith("Wrong recovery code")
    assert not password_works("yet-another-pass-phrase") and password_works(NEW)


@pytest.mark.parametrize("spell", [str.lower, lambda c: c.replace("-", ""), lambda c: c.replace("-", " "),
                                   lambda c: f"  {c}  "])
def test_the_code_is_read_as_it_is_copied_from_paper(client: TestClient, code: str, spell) -> None:
    assert use(new_client(), spell(code)).status_code == 204


def test_a_wrong_code_counts_as_a_failed_login_and_changes_nothing(client: TestClient, code: str,
                                                                   db: sqlite3.Connection) -> None:
    r = use(new_client(), "AAAAA-AAAAA-AAAAA-AAAAA-AAAAA")
    assert r.status_code == 401  # on the login side of the app, a 401 is a wrong secret
    assert r.json()["detail"]["message"] == "Wrong recovery code, or none is turned on."
    assert failures(db) == 1 and stored(db) is not None
    assert password_works(PASSWORD)
    assert use(new_client(), "short").status_code == 401
    assert use(new_client(), code).status_code == 204  # the real one still works, and clears the count
    assert failures(db) == 0


def test_with_no_code_turned_on_every_try_is_wrong_and_counted(client: TestClient, db: sqlite3.Connection) -> None:
    r = use(new_client(), "ABCDE-FGHJK-LMNPQ-RSTUV-WXYZ2")
    assert (r.status_code, r.json()["detail"]["message"]) == (401, "Wrong recovery code, or none is turned on.")
    assert failures(db) == 1 and password_works(PASSWORD)


def test_a_bad_new_password_costs_no_attempt_and_leaves_the_code_unused(client: TestClient, code: str,
                                                                        db: sqlite3.Connection) -> None:
    r = use(new_client(), code, "short")
    assert r.status_code == 400 and "12 to 256 characters" in r.json()["detail"]["message"]
    assert failures(db) == 0 and stored(db) is not None
    weak = use(new_client(), code, "password1234")
    assert weak.status_code == 400 and weak.json()["detail"]["message"] == auth.WEAK_MESSAGE
    assert failures(db) == 0 and stored(db) is not None
    assert use(new_client(), code).status_code == 204


def test_before_a_password_is_set_there_is_nothing_to_recover(anon: TestClient) -> None:
    assert use(anon, "ABCDE-FGHJK-LMNPQ-RSTUV-WXYZ2").status_code == 409


@pytest.mark.usefixtures("clock")
def test_wrong_codes_and_wrong_passwords_share_one_lockout(client: TestClient, code: str, clock: Clock) -> None:
    for _ in range(config.LOGIN_FAILURES_BEFORE_WAIT - 1):
        use(new_client(), "AAAAA-AAAAA-AAAAA-AAAAA-AAAAA")
    r = use(new_client(), "AAAAA-AAAAA-AAAAA-AAAAA-AAAAA")
    assert (r.status_code, r.headers["retry-after"]) == (401, str(config.LOGIN_WAIT_FIRST_SECONDS))
    r = use(new_client(), code)  # the right code is not checked during the wait
    assert (r.status_code, r.headers["retry-after"]) == (429, str(config.LOGIN_WAIT_FIRST_SECONDS))
    assert new_client().post("/api/auth/login", json={"password": PASSWORD}).status_code == 429
    clock.advance(config.LOGIN_WAIT_FIRST_SECONDS)
    assert use(new_client(), code).status_code == 204
    assert password_works(NEW)  # the new password is not behind the old wait


@pytest.mark.usefixtures("clock")
def test_wrong_passwords_lock_the_code_too(client: TestClient, code: str) -> None:
    for _ in range(config.LOGIN_FAILURES_BEFORE_WAIT):
        new_client().post("/api/auth/login", json={"password": OTHER})
    assert use(new_client(), code).status_code == 429


def test_everything_held_for_the_ended_sessions_is_forgotten(client: TestClient, code: str,
                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import preview, preview_jobs

    gone: list[str] = []
    monkeypatch.setattr(preview, "forget_all", lambda: gone.append("previews"))
    monkeypatch.setattr(preview_jobs, "forget_all", lambda: gone.append("jobs"))
    use(new_client(), "AAAAA-AAAAA-AAAAA-AAAAA-AAAAA")
    assert gone == []
    use(new_client(), code)
    assert sorted(gone) == ["jobs", "previews"]


def test_the_code_and_the_new_password_are_not_echoed_or_logged(client: TestClient, code: str,
                                                                db: sqlite3.Connection,
                                                                caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    plain = code.replace("-", "")
    responses = [new_client().post(USE, json={"code": code, "new": NEW, "extra": 1}), use(new_client(), "X" * 25),
                 use(new_client(), code, "short"), use(new_client(), code)]
    assert [r.status_code for r in responses] == [422, 401, 400, 204]
    for r in responses:
        seen = r.text + str(r.headers)
        assert code not in seen and plain not in seen and NEW not in seen
    assert NEW not in caplog.text and code not in caplog.text and plain not in caplog.text
    assert NEW not in "\n".join(db.iterdump())
