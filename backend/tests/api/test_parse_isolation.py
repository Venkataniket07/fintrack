"""A statement is read in a child process that the server can stop. The rest of the suite reads in the
server's own process (tests/conftest.py) to stay fast; these tests turn the child on. Invented data."""

import asyncio
import io
import subprocess
import sys
import threading
import time
from typing import Any

import openpyxl
import pytest
from fastapi.testclient import TestClient

from app import config
from app.api import imports
from tests.fixtures.make import PW

MB = 1024 * 1024


@pytest.fixture(autouse=True)
def child(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "PARSE_ISOLATED", True)


def upload(client: TestClient, data: bytes, name: str = "s.csv", **form: str) -> Any:
    return client.post("/api/imports/preview", files={"file": (name, data)}, data=form)


def code_of(r: Any) -> str:
    return r.json()["detail"]["code"]


def test_the_child_is_on_unless_the_environment_turns_it_off() -> None:
    probe = "from app import config; print(config.PARSE_ISOLATED)"
    for env, shown in (({}, "True"), ({"FINTRACK_PARSE_ISOLATED": "0"}, "False")):
        out = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, env={**__import__("os").environ, **env})
        assert out.stdout.strip() == shown, out.stderr


@pytest.mark.parametrize("name", ["hdfc.csv", "hdfc.xlsx", "hdfc.pdf", "sbi_statement.xlsx"])
def test_a_file_gives_the_same_preview_in_the_child(
    client: TestClient, fx: dict[str, bytes], name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    ext = name.rsplit(".", 1)[1]
    inside = upload(client, fx[name], f"s.{ext}")
    assert inside.status_code == 200, inside.text
    monkeypatch.setattr(config, "PARSE_ISOLATED", False)
    outside = upload(client, fx[name], f"s.{ext}")
    drop = {"token": None}
    assert {**inside.json(), **drop} == {**outside.json(), **drop}


def test_a_locked_pdf_asks_for_its_password_and_then_reads(client: TestClient, fx: dict[str, bytes]) -> None:
    r = upload(client, fx["hdfc_locked.pdf"], "s.pdf")
    assert (r.status_code, code_of(r)) == (422, "password_required")
    assert upload(client, fx["hdfc_locked.pdf"], "s.pdf", password=PW).status_code == 200


def test_too_many_pages_still_says_so(client: TestClient, fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "MAX_PDF_PAGES", 0)
    r = upload(client, fx["hdfc.pdf"], "s.pdf")
    assert (r.status_code, code_of(r)) == (413, "too_many_pages")


def test_a_read_that_takes_too_long_is_stopped_and_says_so(client: TestClient, fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "PARSE_TIMEOUT_SECONDS", -1)  # over at the first check, however fast the child starts
    r = upload(client, fx["hdfc.csv"])
    assert (r.status_code, code_of(r)) == (422, "unreadable")
    assert "too long" in r.json()["detail"]["message"]


def test_a_read_that_runs_out_of_memory_is_a_refusal_not_a_crash(
    client: TestClient, fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "PARSE_MEMORY_BYTES", 25 * MB)  # not enough to start reading
    r = upload(client, fx["hdfc.xlsx"], "s.xlsx")
    assert (r.status_code, code_of(r)) == (422, "unreadable")


def test_a_full_house_is_refused_with_busy(client: TestClient, fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "PARSE_MAX_CONCURRENT", 0)
    r = upload(client, fx["hdfc.csv"])
    assert (r.status_code, code_of(r)) == (429, "busy")


def test_a_far_cell_is_refused_before_any_work(client: TestClient) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws["A1"], ws["XFD1048576"] = "Date", "x"
    out = io.BytesIO()
    wb.save(out)
    r = upload(client, out.getvalue(), "s.xlsx")
    assert (r.status_code, code_of(r)) == (413, "too_many_rows")


def test_a_long_pdf_read_in_the_background_reports_its_pages(
    client: TestClient, fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "BACKGROUND_PDF_PAGES", 0)
    started = upload(client, fx["hdfc.pdf"], "s.pdf", background="true")
    assert started.status_code == 202, started.text
    job_id = started.json()["job_id"]
    deadline = time.monotonic() + 60
    view: dict[str, Any] = {}
    while time.monotonic() < deadline:
        view = client.get(f"/api/imports/jobs/{job_id}").json()
        if view["status"] != "running":
            break
        time.sleep(0.2)
    assert view["status"] == "done", view
    assert view["pages_done"] == view["pages_total"] >= 1
    assert client.get(f"/api/imports/preview/{view['token']}").status_code == 200


def test_a_client_that_goes_away_stops_the_read() -> None:
    class Gone:
        async def is_disconnected(self) -> bool:
            return True

    cancel = threading.Event()

    def work() -> str:
        return "stopped" if cancel.wait(10) else "still going"

    async def go() -> str:
        task = asyncio.ensure_future(asyncio.to_thread(work))
        return await imports.until_done_or_gone(Gone(), task, cancel)  # type: ignore[arg-type]

    assert asyncio.run(go()) == "stopped"
    assert cancel.is_set()


def test_a_client_that_stays_lets_the_read_finish() -> None:
    class Here:
        async def is_disconnected(self) -> bool:
            return False

    cancel = threading.Event()

    async def go() -> str:
        task = asyncio.ensure_future(asyncio.to_thread(time.sleep, 0.2))
        await imports.until_done_or_gone(Here(), task, cancel)  # type: ignore[arg-type]
        return "finished"

    assert asyncio.run(go()) == "finished"
    assert not cancel.is_set()
