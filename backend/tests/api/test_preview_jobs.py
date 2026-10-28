"""A long PDF read in the background: a job id at once, progress while it reads, the held preview when
it is done. The slow reader is a fake that goes one page at a time when the test lets it. All data is invented."""

import hashlib
import threading
import time
from collections.abc import Iterator
from typing import Any

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import config, parsers
from app.services import preview, preview_jobs
from tests.api.conftest import BASE, PASSWORD
from tests.fixtures.make import PW

PDF = b"%PDF-1.4 stands in for a long statement; the reader is a fake"
PAGES = 60  # more than the 50 that make a read long
WAIT = 5.0  # seconds a test waits for a thread before it calls the run stuck


class SlowParser:
    """Stands in for `parsers.parse_file` on a PDF: one page is read for each `read_pages` call."""

    def __init__(self, df: pd.DataFrame, bank: str | None, pages: int) -> None:
        self.df, self.bank, self.pages = df, bank, pages
        self.calls = 0
        self.passwords: list[str | None] = []
        self.fail: Exception | None = None
        self.free = False  # read every page without waiting
        self._go = threading.Semaphore(0)
        self._read = threading.Semaphore(0)

    def __call__(self, name: str, data: bytes, password: str | None = None, max_pages: int | None = None,
                 progress: Any = None) -> tuple[pd.DataFrame, str | None]:
        self.calls += 1
        self.passwords.append(password)
        for n in range(1, self.pages + 1):
            if not self.free and not self._go.acquire(timeout=WAIT):
                raise TimeoutError("the test never let the next page through")
            if progress is not None:
                progress(n, self.pages)
            self._read.release()
        if self.fail is not None:
            raise self.fail
        return self.df, self.bank

    def read_pages(self, n: int) -> None:
        """Let `n` pages through and wait until each has been reported."""
        for _ in range(n):
            self._go.release()
            assert self._read.acquire(timeout=WAIT)

    def read_all(self) -> None:
        self.free = True
        self._go.release(self.pages)


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    preview.forget_all()
    preview_jobs.forget_all()
    yield
    preview_jobs.forget_all()


@pytest.fixture
def slow(monkeypatch: pytest.MonkeyPatch, fx: dict[str, bytes]) -> SlowParser:
    df, bank = parsers.parse_file("x.xlsx", fx["hdfc_statement.xlsx"])  # the real rows the fake will hand back
    fake = SlowParser(df, bank, PAGES)
    monkeypatch.setattr(parsers, "parse_file", fake)
    monkeypatch.setattr(parsers, "pdf_page_count", lambda *_: fake.pages)
    return fake


def upload(client: TestClient, data: bytes = PDF, name: str = "long.pdf", **form: str) -> Any:
    return client.post("/api/imports/preview", files={"file": (name, data)}, data=form)


def job(client: TestClient, job_id: str) -> dict[str, Any]:
    r = client.get(f"/api/imports/jobs/{job_id}")
    assert r.status_code == 200, r.text
    return r.json()


def finished(client: TestClient, job_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + WAIT
    while time.monotonic() < deadline:
        j = job(client, job_id)
        if j["status"] != "running":
            return j
        time.sleep(0.01)
    raise AssertionError("the job never finished")


def code_of(r: Any) -> str:
    return r.json()["detail"]["code"]


def test_a_long_pdf_asked_for_in_the_background_returns_a_job_and_then_its_progress(
        client: TestClient, slow: SlowParser) -> None:
    r = upload(client, background="true")
    assert r.status_code == 202, r.text
    started = r.json()
    assert (started["status"], started["pages_done"], started["pages_total"], started["token"], started["error"]) == (
        "running", 0, PAGES, None, None)

    slow.read_pages(10)
    assert (job(client, started["job_id"])["pages_done"], job(client, started["job_id"])["status"]) == (10, "running")
    slow.read_pages(PAGES - 10)

    done = finished(client, started["job_id"])
    assert (done["status"], done["pages_done"], done["pages_total"], done["error"]) == ("done", PAGES, PAGES, None)
    assert done["token"] and slow.calls == 1


def test_the_finished_job_names_a_preview_that_reads_like_a_direct_one(
        client: TestClient, slow: SlowParser, fx: dict[str, bytes]) -> None:
    slow.read_all()
    token = finished(client, upload(client, background="true").json()["job_id"])["token"]

    p = client.get(f"/api/imports/preview/{token}")
    assert p.status_code == 200, p.text
    direct = client.post("/api/imports/preview", files={"file": ("a.xlsx", fx["hdfc_statement.xlsx"])}).json()
    mine = p.json()
    assert mine["file_type"] == "pdf" and mine["bank"] == direct["bank"]
    assert (mine["rows"], mine["totals"], mine["balance"]["status"]) == (direct["rows"], direct["totals"], "pass")
    rows = client.get(f"/api/imports/preview/{token}/rows").json()["rows"]
    assert len(rows) == direct["rows"]


def test_without_asking_a_long_pdf_is_read_in_the_request(client: TestClient, slow: SlowParser) -> None:
    slow.read_all()
    r = upload(client)
    assert r.status_code == 200 and r.json()["token"] and "job_id" not in r.json()


@pytest.mark.parametrize("pages", [1, config.BACKGROUND_PDF_PAGES])
def test_a_pdf_that_is_not_long_is_read_in_the_request_even_when_asked(
        client: TestClient, slow: SlowParser, pages: int) -> None:
    slow.pages = pages
    slow.read_all()
    r = upload(client, background="true")
    assert r.status_code == 200 and "job_id" not in r.json()


def test_a_spreadsheet_is_read_in_the_request_even_when_asked(client: TestClient, fx: dict[str, bytes]) -> None:
    r = upload(client, fx["hdfc_statement.xlsx"], "s.xlsx", background="true")
    assert r.status_code == 200 and r.json()["file_type"] == "xlsx"


def test_a_pdf_over_the_page_limit_is_refused_as_usual(client: TestClient, slow: SlowParser) -> None:
    slow.pages = config.MAX_PDF_PAGES + 1
    slow.fail = parsers.TooManyPages(slow.pages, config.MAX_PDF_PAGES)
    slow.read_all()
    r = upload(client, background="true")
    assert r.status_code == 413 and code_of(r) == "too_many_pages"


def test_a_failed_read_says_so_in_fixed_words_and_never_quotes_the_library(client: TestClient, slow: SlowParser) -> None:
    slow.fail = ValueError("NARRATION SECRET 12345")
    slow.read_all()
    j = finished(client, upload(client, background="true").json()["job_id"])
    assert j["status"] == "failed" and j["token"] is None
    assert j["error"] == {"code": "unreadable", "message": "This file could not be read as a bank statement."}
    assert "SECRET" not in str(j)


def test_a_refusal_of_the_file_keeps_its_code(client: TestClient, slow: SlowParser) -> None:
    slow.df = pd.DataFrame(columns=parsers.COLS)  # read fine, but nothing in it
    slow.read_all()
    j = finished(client, upload(client, background="true").json()["job_id"])
    assert j["status"] == "failed" and j["error"] == {
        "code": "no_transactions", "message": "No transactions were found in this file."}


def test_a_password_is_asked_for_before_any_job_starts(client: TestClient, slow: SlowParser,
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    def locked(*_: object) -> int:
        raise parsers.PasswordRequired("locked")

    monkeypatch.setattr(parsers, "pdf_page_count", locked)
    r = upload(client, background="true")
    assert r.status_code == 422 and code_of(r) == "password_required"
    assert slow.calls == 0


def test_the_password_reaches_the_reader_and_is_kept_nowhere_else(client: TestClient, slow: SlowParser) -> None:
    slow.read_all()
    started = upload(client, background="true", password=PW)
    assert started.status_code == 202 and PW not in started.text
    done = finished(client, started.json()["job_id"])
    assert PW not in str(done) and PW not in repr(
        preview_jobs.get(started.json()["job_id"], hashlib.sha256(client.cookies[config.SESSION_COOKIE].encode()).hexdigest()))
    assert slow.passwords == [PW]


def test_an_unknown_bank_is_refused_before_a_job_starts(client: TestClient, slow: SlowParser) -> None:
    r = upload(client, background="true", bank="Nowhere Bank")
    assert r.status_code == 400 and code_of(r) == "unknown_bank"
    assert slow.calls == 0


def test_only_a_few_reads_run_at_once(client: TestClient, slow: SlowParser) -> None:
    ids = [upload(client, background="true").json()["job_id"] for _ in range(config.PREVIEW_MAX_JOBS)]
    r = upload(client, background="true")
    assert r.status_code == 429 and code_of(r) == "busy"

    slow.read_all()
    for job_id in ids:
        assert finished(client, job_id)["status"] == "done"
    assert upload(client, background="true").status_code == 202  # a place is free again


def test_an_unknown_job_is_a_404(client: TestClient) -> None:
    r = client.get("/api/imports/jobs/nothing-like-it")
    assert r.status_code == 404 and code_of(r) == "job_not_found"


def test_a_job_needs_the_session(anon: TestClient) -> None:
    assert anon.get("/api/imports/jobs/x").status_code == 401


def test_a_finished_job_is_forgotten_when_the_previews_are(client: TestClient, slow: SlowParser,
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    slow.read_all()
    job_id = finished(client, upload(client, background="true").json()["job_id"])["job_id"]
    now = time.monotonic()
    monkeypatch.setattr(preview, "clock", lambda: now + config.PREVIEW_TTL_SECONDS + 1)
    r = client.get(f"/api/imports/jobs/{job_id}")
    assert r.status_code == 404 and code_of(r) == "job_not_found"


def test_a_job_and_its_preview_carry_the_session_that_started_them(client: TestClient, slow: SlowParser) -> None:
    slow.read_all()
    job = finished(client, upload(client, background="true").json()["job_id"])
    session = hashlib.sha256(client.cookies[config.SESSION_COOKIE].encode()).hexdigest()
    assert preview_jobs._jobs[job["job_id"]].owner == session
    assert preview.held(job["token"], session).owner == session


def test_another_browsers_logout_keeps_my_job(client: TestClient, slow: SlowParser) -> None:
    slow.read_all()
    job_id = finished(client, upload(client, background="true").json()["job_id"])["job_id"]
    other = TestClient(client.app, base_url=BASE)
    assert other.post("/api/auth/login", json={"password": PASSWORD}).status_code == 200
    assert other.post("/api/auth/logout").status_code == 204
    assert client.get(f"/api/imports/jobs/{job_id}").status_code == 200


def test_changing_the_password_forgets_the_jobs_of_the_sessions_it_ends(client: TestClient, slow: SlowParser) -> None:
    slow.read_all()
    mine = finished(client, upload(client, background="true").json()["job_id"])["job_id"]
    other = TestClient(client.app, base_url=BASE)
    assert other.post("/api/auth/login", json={"password": PASSWORD}).status_code == 200
    theirs = finished(other, upload(other, background="true").json()["job_id"])["job_id"]
    assert client.post("/api/auth/password", json={"current": PASSWORD, "new": "another-pass-phrase"}).status_code == 204
    assert client.get(f"/api/imports/jobs/{mine}").status_code == 200
    assert theirs not in preview_jobs._jobs


def test_another_session_cannot_read_my_job(client: TestClient, slow: SlowParser) -> None:
    slow.read_all()
    job_id = finished(client, upload(client, background="true").json()["job_id"])["job_id"]
    other = TestClient(client.app, base_url=BASE)
    assert other.post("/api/auth/login", json={"password": PASSWORD}).status_code == 200
    r = other.get(f"/api/imports/jobs/{job_id}")
    assert r.status_code == 404 and code_of(r) == "job_not_found"  # as for a job that never existed


def test_logging_out_forgets_the_jobs(client: TestClient, slow: SlowParser) -> None:
    slow.read_all()
    job_id = finished(client, upload(client, background="true").json()["job_id"])["job_id"]
    assert client.post("/api/auth/logout").status_code == 204
    assert client.post("/api/auth/login", json={"password": PASSWORD}).status_code == 200
    assert client.get(f"/api/imports/jobs/{job_id}").status_code == 404


def test_a_real_pdf_is_read_in_the_background_and_gives_the_same_preview(
        client: TestClient, fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    direct = upload(client, fx["hdfc.pdf"], "s.pdf").json()
    pages = parsers.pdf_page_count(fx["hdfc.pdf"])
    monkeypatch.setattr(config, "BACKGROUND_PDF_PAGES", 0)  # so the small fixture counts as long

    r = upload(client, fx["hdfc.pdf"], "s.pdf", background="true")
    assert r.status_code == 202 and r.json()["pages_total"] == pages
    done = finished(client, r.json()["job_id"])
    assert (done["status"], done["pages_done"], done["pages_total"]) == ("done", pages, pages)

    mine = client.get(f"/api/imports/preview/{done['token']}").json()
    assert (mine["rows"], mine["totals"], mine["balance"], mine["file_hash"]) == (
        direct["rows"], direct["totals"], direct["balance"], direct["file_hash"])
