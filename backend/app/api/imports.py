import asyncio
import threading
from typing import Annotated, TypeVar

from fastapi import APIRouter, HTTPException, Query, Request, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from pydantic import BaseModel, Field

from app import config
from app.api.deps import MAX_OFFSET, Conn, Session
from app.repo.db import Connection
from app.parsers import PasswordRequired
from app.services import after_import
from app.services import preview as service
from app.services import preview_jobs as jobs
from app.services.imports import CommitRequest, CommitResult, NewAccountRequest
from app.services.preview import Preview, PreviewError, RowsPage

router = APIRouter(prefix="/api/imports", tags=["imports"])

# Preview errors carry {"code", "message"} as `detail`, so the screen can ask for a password or a bank.
_STATUS = {
    "file_too_large": 413, "too_many_pages": 413, "too_many_rows": 413, "unsupported_file": 415,
    "password_required": 422, "encrypted_workbook": 422, "unreadable": 422, "no_transactions": 422, "no_text": 422,
    "unknown_bank": 400, "preview_expired": 410, "one_file": 400, "busy": 429, "job_not_found": 404,
    "cancelled": 499, "bank_required": 400, "account_required": 400, "invalid_account": 400, "wrong_account_kind": 400,
    "account_not_found": 404, "bank_mismatch": 409, "account_number_mismatch": 409, "account_exists": 409,
    "balance_check_failed": 409, "storage_failed": 500, "upload_quota_exceeded": 409, "import_not_found": 404,
}


def _http(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=_STATUS[code], detail={"code": code, "message": message})


T = TypeVar("T")


async def until_done_or_gone(request: Request, work: "asyncio.Future[T]", cancel: threading.Event) -> T:
    """Wait for `work`. If the client disconnects first, set `cancel`, which stops the read (and its child
    process), and still wait for `work` to end: it does so at once."""
    while True:
        done, _ = await asyncio.wait({work}, timeout=0.5)
        if done:
            return work.result()
        if not cancel.is_set() and await request.is_disconnected():
            cancel.set()


@router.post("/preview", response_model=Preview | jobs.JobView)
async def preview_file(request: Request, conn: Conn, session: Session, response: Response) -> Preview | jobs.JobView:
    """Parse and check one statement. Writes nothing; the result is held in memory under its token.
    The password is used for this request only.

    Multipart form: `file` (exactly one), and optionally `password`, `bank`, `background`. The form is read here,
    after the session has been checked, not by FastAPI before it: a client without a session costs nothing.

    With `background=true`, a PDF of more than 50 pages (up to the page limit) is not read in this request:
    the answer is a job (status 202) to poll at `/api/imports/jobs/{job_id}`, which names the token when done.
    Any other file is read now, whatever `background` says."""
    form = await request.form(max_files=2, max_fields=8)
    try:
        files = [f for f in form.getlist("file") if isinstance(f, UploadFile)]
        if not files:
            raise HTTPException(status_code=422, detail=[{"loc": ["body", "file"], "msg": "Field required", "type": "missing"}])
        if len(files) != 1:
            raise _http("one_file", "Send one file at a time.")
        name = files[0].filename or ""
        data = files[0].file.read(config.MAX_UPLOAD_BYTES + 1)  # one byte over is enough to refuse it
        password, bank = str(form.get("password") or "") or None, str(form.get("bank") or "") or None
        background = str(form.get("background") or "").lower() in ("true", "1", "on", "yes")
    finally:
        await form.close()
    cancel = threading.Event()
    work = asyncio.ensure_future(run_in_threadpool(_read, conn, response, session, name, data, password, bank, background, cancel))
    return await until_done_or_gone(request, work, cancel)


def _read(conn: Connection, response: Response, session: str, name: str, data: bytes, password: str | None,
          bank: str | None, background: bool, cancel: threading.Event) -> Preview | jobs.JobView:
    try:
        if background and (pages := jobs.pages_if_long(data, password)) is not None:
            service.check_bank(bank)
            response.status_code = 202
            return jobs.start(name, data, password, pages, session)
        return service.preview_file(conn, name, data, password, bank, session, cancel)
    except PasswordRequired:
        raise _http("password_required", "This PDF is password protected, or the password is wrong.") from None
    except PreviewError as e:
        raise _http(e.code, str(e)) from None


@router.get("/jobs/{job_id}", response_model=jobs.JobView)
def get_job(job_id: str, session: Session) -> jobs.JobView:
    """How far a background read has got. When `status` is `done`, `token` is the held preview: read it at
    `/api/imports/preview/{token}`. When `failed`, `error` has the same `{code, message}` a direct preview gives."""
    try:
        return jobs.get(job_id, session)
    except PreviewError as e:
        raise _http(e.code, str(e)) from None


@router.get("/preview/{token}/rows", response_model=RowsPage)
def get_preview_rows(
    token: str,
    session: Session,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    flagged: bool = False,
) -> RowsPage:
    """A page of the parsed rows, oldest first; `flagged=true` keeps only rows with a check flag."""
    try:
        return service.preview_rows(token, offset, limit, flagged, session)
    except PreviewError as e:
        raise _http(e.code, str(e)) from None


@router.get("/preview/{token}", response_model=Preview)
def get_preview(token: str, conn: Conn, session: Session, bank: str | None = None) -> Preview:
    """The held preview again, matched against the accounts as they are now, optionally for another bank."""
    try:
        return service.get_preview(conn, token, bank, session)
    except PreviewError as e:
        raise _http(e.code, str(e)) from None


class NewAccountBody(BaseModel):
    kind: str
    name: str


class CommitBody(BaseModel):
    token: str
    account_id: int | None = None
    new_account: NewAccountBody | None = None
    bank: str | None = None
    accept_breaks: bool = False
    expected_rows_new: int | None = Field(None, ge=0)
    skip_deposit: bool = False


@router.post("/commit", response_model=CommitResult)
def commit_preview(body: CommitBody, conn: Conn, session: Session) -> CommitResult:
    """Import a held preview into an account. Refuses a failed balance check unless `accept_breaks`, and
    an account whose number is not the statement's. `expected_rows_new` is the count the user saw: the
    result says `counts_changed` when the real count differs. The steps after the import (payees, suggestions)
    run in the background; the result says `steps: running` and `/{import_id}/steps` tells when they are done."""
    new = NewAccountRequest(body.new_account.kind, body.new_account.name) if body.new_account else None
    try:
        return after_import.commit(conn, CommitRequest(
            body.token, body.account_id, new, body.bank, body.accept_breaks, body.expected_rows_new,
            body.skip_deposit), session)
    except PreviewError as e:
        raise _http(e.code, str(e)) from None


@router.get("/{import_id}/steps", response_model=after_import.Steps)
def get_steps(import_id: int, conn: Conn) -> after_import.Steps:
    """Whether the steps after an import have finished: running, done, or failed (they run again at the next start)."""
    try:
        return after_import.steps(conn, import_id)
    except PreviewError as e:
        raise _http(e.code, str(e)) from None
