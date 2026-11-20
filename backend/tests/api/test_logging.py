"""What the log holds: an access line with no query string, a request id that the client can quote, audit lines for
logins, and a rotating file. All data is invented."""

import logging
import logging.handlers
import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import logs
from tests.api.conftest import BASE, PASSWORD


@pytest.fixture
def access(caplog: pytest.LogCaptureFixture) -> pytest.LogCaptureFixture:
    caplog.set_level(logging.DEBUG, logger="app")
    return caplog


def lines(caplog: pytest.LogCaptureFixture, name: str) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == name]


def test_access_line_has_the_path_and_no_query(client: TestClient, access: pytest.LogCaptureFixture) -> None:
    r = client.get("/api/transactions", params={"q": "rent to Asha Verma"})
    assert r.status_code == 200
    text = "\n".join(lines(access, "app.access"))
    assert "GET /api/transactions 200" in text
    assert "Asha" not in text and "q=" not in text


def test_every_answer_carries_a_request_id_that_the_log_repeats(client: TestClient, access: pytest.LogCaptureFixture) -> None:
    r = client.get("/api/transactions")
    rid = r.headers["x-request-id"]
    assert re.fullmatch(r"[0-9a-f]{12}", rid)
    assert any(line.endswith(rid) for line in lines(access, "app.access"))


def test_a_refused_request_is_logged_too(anon: TestClient, access: pytest.LogCaptureFixture) -> None:
    assert anon.get("/api/transactions").status_code == 401
    assert any("GET /api/transactions 401" in line for line in lines(access, "app.access"))


def test_a_preview_token_in_the_path_is_not_logged(client: TestClient, access: pytest.LogCaptureFixture) -> None:
    client.get("/api/imports/preview/secrettoken123/rows")
    text = "\n".join(lines(access, "app.access"))
    assert "/api/imports/preview/" in text
    assert "secrettoken123" not in text


def test_the_server_fault_reference_is_the_request_id(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(_: object) -> list[object]:
        raise RuntimeError("invented fault")

    monkeypatch.setattr("app.api.accounts.service.list_accounts", boom)
    c = TestClient(client.app, base_url=BASE, raise_server_exceptions=False, cookies=client.cookies)
    r = c.get("/api/accounts")
    assert r.status_code == 500
    assert r.json()["detail"]["request_id"] == r.headers["x-request-id"]


def test_health_polling_stays_out_of_the_default_log(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="app")
    client.get("/api/health")
    assert not [line for line in lines(caplog, "app.access") if "/api/health" in line]


def test_logins_leave_audit_lines_without_the_password(anon: TestClient, access: pytest.LogCaptureFixture) -> None:
    anon.post("/api/auth/setup", json={"password": PASSWORD})
    anon.post("/api/auth/logout")
    assert anon.post("/api/auth/login", json={"password": "not-the-password"}).status_code == 401
    assert anon.post("/api/auth/login", json={"password": PASSWORD}).status_code == 200
    text = "\n".join(r.getMessage() for r in access.records if r.name == "app.services.auth")
    for expected in ("password set", "logout", "wrong password", "login ok"):
        assert expected in text
    assert PASSWORD not in text and "not-the-password" not in text


def test_a_lockout_is_logged(anon: TestClient, access: pytest.LogCaptureFixture) -> None:
    anon.post("/api/auth/setup", json={"password": PASSWORD})
    anon.post("/api/auth/logout")
    for _ in range(6):
        anon.post("/api/auth/login", json={"password": "wrong-wrong-1"})
    text = "\n".join(r.getMessage() for r in access.records if r.name == "app.services.auth")
    assert "refused" in text


@pytest.mark.parametrize("given, expected", [
    (None, logging.INFO), ("debug", logging.DEBUG), ("WARNING", logging.WARNING), ("nonsense", logging.INFO), ("", logging.INFO)])
def test_level_from_the_environment(given: str | None, expected: int) -> None:
    assert logs.level_from(given) == expected


@pytest.fixture
def clean_app_logger() -> Iterator[logging.Logger]:
    log = logging.getLogger("app")
    before, level = list(log.handlers), log.level
    yield log
    for h in list(log.handlers):
        if h not in before:
            log.removeHandler(h)
            h.close()
    log.setLevel(level)


def test_configure_writes_a_rotating_file(tmp_path: Path, clean_app_logger: logging.Logger) -> None:
    logs.configure(tmp_path / "logs", level="INFO")
    logging.getLogger("app.test").info("hello from a test")
    for h in clean_app_logger.handlers:
        h.flush()
    text = (tmp_path / "logs" / "fintrack.log").read_text(encoding="utf-8")
    assert "hello from a test" in text and "INFO" in text
    rotating = [h for h in clean_app_logger.handlers if isinstance(h, logging.handlers.RotatingFileHandler)]
    assert rotating and rotating[0].maxBytes > 0 and rotating[0].backupCount >= 1


def test_configure_twice_adds_no_second_handler(tmp_path: Path, clean_app_logger: logging.Logger) -> None:
    logs.configure(tmp_path / "logs", level="INFO")
    first = len(clean_app_logger.handlers)
    logs.configure(tmp_path / "logs", level="INFO")
    assert len(clean_app_logger.handlers) == first


@pytest.mark.usefixtures("clean_app_logger")
def test_an_unwritable_log_folder_does_not_stop_the_app(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x")
    logs.configure(blocker / "logs", level="INFO")  # a folder cannot be made under a file
    logging.getLogger("app.test").info("still fine")


def _service_logs_during(client: TestClient, monkeypatch: pytest.MonkeyPatch, message: str) -> None:
    from app.api import accounts

    real = accounts.service.list_accounts

    def noisy(conn: object) -> object:
        logging.getLogger("app.services.test").warning(message)
        return real(conn)  # type: ignore[arg-type]

    monkeypatch.setattr(accounts.service, "list_accounts", noisy)
    assert client.get("/api/accounts").status_code == 200


def _written(tmp_path: Path, clean_app_logger: logging.Logger) -> str:
    for h in clean_app_logger.handlers:
        h.flush()
    return (tmp_path / "logs" / "fintrack.log").read_text(encoding="utf-8")


def test_a_line_a_service_writes_during_a_request_names_that_request(
        client: TestClient, tmp_path: Path, clean_app_logger: logging.Logger, monkeypatch: pytest.MonkeyPatch) -> None:
    logs.configure(tmp_path / "logs", level="INFO")
    _service_logs_during(client, monkeypatch, "service line one")
    first = client.get("/api/accounts").headers["x-request-id"]
    text = _written(tmp_path, clean_app_logger)
    line = next(ln for ln in text.splitlines() if "service line one" in ln)
    assert re.search(r"\[[0-9a-f]{12}\] service line one", line)
    assert first not in line  # the id belongs to the request that wrote it, not to a later one


def test_each_request_keeps_its_own_id_in_the_lines_it_causes(
        client: TestClient, tmp_path: Path, clean_app_logger: logging.Logger, monkeypatch: pytest.MonkeyPatch) -> None:
    logs.configure(tmp_path / "logs", level="INFO")
    _service_logs_during(client, monkeypatch, "again")
    client.get("/api/accounts")
    ids = re.findall(r"\[([0-9a-f]{12})\] again", _written(tmp_path, clean_app_logger))
    assert len(ids) == 2 and ids[0] != ids[1]


def test_a_line_written_outside_a_request_has_a_dash(tmp_path: Path, clean_app_logger: logging.Logger) -> None:
    logs.configure(tmp_path / "logs", level="INFO")
    logging.getLogger("app.test").info("at startup")
    assert "[-] at startup" in _written(tmp_path, clean_app_logger)
