"""First setup needs the code the app prints where it was started, so the first browser to reach a new install does
not own it. Invented data."""

import re
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.services import auth as service
from tests.api.conftest import BASE, PASSWORD

CODE = re.compile(r"[A-Z2-9]{4}(-[A-Z2-9]{4}){3}")


@pytest.fixture(autouse=True)
def required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "SETUP_CODE_REQUIRED", True)
    monkeypatch.setattr(service, "_setup_code", None)


def setup(c: TestClient, code: str | None) -> int:
    body = {"password": PASSWORD} if code is None else {"password": PASSWORD, "code": code}
    return c.post("/api/auth/setup", json=body).status_code


def test_setup_without_the_code_is_refused(anon: TestClient, db: sqlite3.Connection) -> None:
    code = service.open_setup(db)
    assert code is not None and CODE.fullmatch(code)
    assert setup(anon, None) == 403
    assert setup(anon, "AAAA-AAAA-AAAA-AAAA") == 403
    assert anon.get("/api/auth/status").json()["password_set"] is False


def test_setup_with_the_code_works_once(anon: TestClient, db: sqlite3.Connection) -> None:
    code = service.open_setup(db)
    assert code is not None
    assert setup(anon, code.lower().replace("-", " ")) == 200  # typed by eye: case and the dashes do not matter
    assert anon.get("/api/auth/status").json()["logged_in"] is True
    other = TestClient(app, base_url=BASE)
    assert setup(other, code) == 409  # a password is set; the code says nothing more


def test_the_refusal_does_not_say_the_code(anon: TestClient, db: sqlite3.Connection) -> None:
    code = service.open_setup(db)
    assert code is not None
    r = anon.post("/api/auth/setup", json={"password": PASSWORD, "code": "WRONG"})
    assert r.status_code == 403 and code not in r.text


def test_no_code_made_means_no_setup(anon: TestClient) -> None:
    assert setup(anon, "") == 403  # fails closed: the app made no code (it did not start through its lifespan)
    assert setup(anon, "AAAA-AAAA-AAAA-AAAA") == 403


def test_a_set_up_database_gets_no_code(anon: TestClient, db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "SETUP_CODE_REQUIRED", False)
    assert setup(anon, None) == 200
    monkeypatch.setattr(config, "SETUP_CODE_REQUIRED", True)
    assert service.open_setup(db) is None


def test_each_start_makes_a_new_code(db: sqlite3.Connection) -> None:
    first, second = service.open_setup(db), service.open_setup(db)
    assert first and second and first != second
    assert setup(TestClient(app, base_url=BASE), first) == 403  # the old one no longer works


def test_start_prints_the_code_in_the_console_and_only_there(db: sqlite3.Connection, capsys: pytest.CaptureFixture[str],
                                                             caplog: pytest.LogCaptureFixture) -> None:
    with TestClient(app, base_url=BASE) as c:
        err = capsys.readouterr().err
        found = CODE.search(err)
        assert found and "setup code" in err
        assert found.group(0) not in caplog.text
        assert setup(c, found.group(0)) == 200
    with TestClient(app, base_url=BASE):
        assert CODE.search(capsys.readouterr().err) is None  # set up now: nothing to show
