"""Read a long PDF in the background. A request for a PDF of more than `BACKGROUND_PDF_PAGES` pages
that asks for it gets a job id at once; the page reads, parse and checks run in a thread, and the caller polls
the job for its progress. A finished job names the held preview, which is then read like any other (`get_preview`).

Jobs live in memory, like held previews: a restart or a logout forgets them. The PDF password goes to the
reading thread and is never kept on the job. A failure carries a code and a fixed message, never the library's text.
"""

import secrets
import threading
from dataclasses import dataclass

from app import config, parsers
from app.services import preview
from app.services.preview import PreviewError

RUNNING, DONE, FAILED = "running", "done", "failed"


class JobError(PreviewError):
    """A refusal about a job rather than about the file."""


class Busy(JobError):
    code = "busy"


class UnknownJob(JobError):
    code = "job_not_found"


@dataclass(frozen=True)
class JobFailure:
    code: str
    message: str


@dataclass(frozen=True)
class JobView:
    job_id: str
    status: str  # running | done | failed
    pages_done: int
    pages_total: int
    token: str | None = None  # the held preview, when done
    error: JobFailure | None = None  # when failed


@dataclass
class _Job:
    job_id: str
    pages_total: int
    owner: str | None  # the session that started it
    pages_done: int = 0
    status: str = RUNNING
    token: str | None = None
    error: JobFailure | None = None
    finished: float | None = None  # preview.clock() when it ended


_lock = threading.Lock()
_jobs: dict[str, _Job] = {}


def _drop_expired() -> None:
    cutoff = preview.clock() - config.PREVIEW_TTL_SECONDS
    for job_id in [j for j, job in _jobs.items() if job.finished is not None and job.finished <= cutoff]:
        del _jobs[job_id]


def forget_all() -> None:
    with _lock:
        _jobs.clear()


def forget_session(owner: str) -> None:
    """On that session's logout. A job still reading finishes into nothing: its entry is gone."""
    with _lock:
        for job_id in [j for j, job in _jobs.items() if job.owner == owner]:
            del _jobs[job_id]


def forget_others(owner: str) -> None:
    """When a password change ends every other session. A job still reading finishes into nothing."""
    with _lock:
        for job_id in [j for j, job in _jobs.items() if job.owner != owner]:
            del _jobs[job_id]


def pages_if_long(data: bytes, password: str | None) -> int | None:
    """The page count of a PDF that is worth reading in the background, else None: not a PDF, short, too big a
    file, or over the page limit (the ordinary read refuses that with its usual message). A missing or wrong
    password raises `parsers.PasswordRequired` here, so the caller asks for it before any job starts."""
    if len(data) > config.MAX_UPLOAD_BYTES or preview.sniff(data) != "pdf":
        return None
    try:
        pages = parsers.pdf_page_count(data, password)
    except parsers.PasswordRequired:
        raise
    except Exception:  # a damaged PDF: the ordinary read reports it in its usual words
        return None
    return pages if config.BACKGROUND_PDF_PAGES < pages <= config.MAX_PDF_PAGES else None


def _view(job: _Job) -> JobView:
    return JobView(job.job_id, job.status, job.pages_done, job.pages_total, job.token, job.error)


def _failure(e: BaseException) -> JobFailure:
    if isinstance(e, parsers.PasswordRequired):
        return JobFailure("password_required", "This PDF is password protected, or the password is wrong.")
    if isinstance(e, PreviewError):
        return JobFailure(e.code, str(e))
    return JobFailure("unreadable", "This file could not be read as a bank statement.")


def _read(job_id: str, name: str, data: bytes, password: str | None, owner: str | None) -> None:
    def progress(done: int, total: int) -> None:
        with _lock:
            if (job := _jobs.get(job_id)) is not None:
                job.pages_done, job.pages_total = done, total

    token: str | None = None
    error: JobFailure | None = None
    try:
        token = preview.hold_file(name, data, password, progress, owner)
    except Exception as e:  # nothing may escape the thread unreported: the job would stay "running" for ever
        error = _failure(e)
    with _lock:
        if (job := _jobs.get(job_id)) is not None:
            job.status = DONE if error is None else FAILED
            job.token, job.error, job.finished = token, error, preview.clock()


def start(name: str, data: bytes, password: str | None, pages: int, owner: str | None = None) -> JobView:
    """Begin reading `data` (a PDF of `pages` pages) for `owner` and return at once."""
    with _lock:
        _drop_expired()
        if sum(1 for j in _jobs.values() if j.status == RUNNING) >= config.PREVIEW_MAX_JOBS:
            raise Busy("Other statements are still being read. Wait for one to finish, then try again.")
        job = _Job(secrets.token_urlsafe(12), pages, owner)
        _jobs[job.job_id] = job
        view = _view(job)
    threading.Thread(target=_read, args=(job.job_id, name, data, password, owner), daemon=True).start()
    return view


def get(job_id: str, owner: str | None = None) -> JobView:
    """A job's progress, if `owner` started it; another session's job is refused like an unknown one."""
    with _lock:
        _drop_expired()
        job = _jobs.get(job_id)
        if job is None or job.owner != owner:
            raise UnknownJob("That job is unknown or has expired. Choose the file again.")
        return _view(job)
