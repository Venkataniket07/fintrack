"""The queue as the Jobs page reads it: what a job is in words, how far it has got, what a person may do to it, and the
schedules. Reads and the three actions (cancel, retry, switch a schedule). Nothing here runs a job.

A job's payload is never shown: it holds ids, and the title is made from what the ids point at.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass

from app.repo import jobs as repo
from app.repo import rules as rules_repo
from app.repo import schedules as sched_repo
from app.repo.db import Connection
from app.services import after_import, imports, rules_apply
from app.services import jobs as service


class JobError(Exception):
    """Something the person can act on; `code` is a key of the API's status table."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Progress:
    done: int
    total: int | None
    unit: str


@dataclass(frozen=True)
class View:
    job: repo.Job
    kind: str
    title: str
    progress: Progress | None
    cancellable: bool
    retryable: bool


@dataclass(frozen=True)
class EventView:
    at: str
    event: str
    text: str
    to_state: str
    attempt: int


@dataclass(frozen=True)
class Overview:
    counts: dict[str, int]  # every state, and "all"; not cut by the filters
    jobs: list[View]
    running: bool  # whether this process is running job workers


@dataclass(frozen=True)
class ScheduleView:
    schedule: sched_repo.Schedule
    title: str
    about: str


KINDS = {
    rules_apply.JOB_TYPE: "Applying rules",
    after_import.JOB_TYPE: "After an import",
    after_import.UNDO_JOB_TYPE: "After an undo",
    "jobs.prune": "Housekeeping",
}
# A rules job is resumed on the Rules page: the run it walks is what holds the progress, and a job put back in the queue
# would find the run no longer running and do nothing.
_NOT_RETRYABLE = {rules_apply.JOB_TYPE}
_SCHEDULES = {"jobs.prune": ("Housekeeping", "Removes finished jobs older than 30 days")}
_EVENTS = {
    "enqueued": "Added", "succeeded": "Done", "retry_wait": "Failed, will try again", "dead": "Gave up",
    "cancelled": "Stopped", "cancel_requested": "Stop asked for", "released": "Handed back when the app stopped",
    "retried": "Tried again by hand",
}
_TAKEN_BACK = {"lease_expired": "The worker stopped answering", "process_ended": "The app was restarted"}


def _payload_int(job: repo.Job, key: str) -> int | None:
    try:
        value = json.loads(job.payload).get(key)
    except (ValueError, AttributeError):
        return None
    return value if isinstance(value, int) else None


def _steps_done(job: repo.Job) -> int:
    try:
        return len(json.loads(job.checkpoint or "{}").get("done") or [])
    except (ValueError, AttributeError, TypeError):
        return 0


def _rules(conn: Connection, job: repo.Job) -> tuple[str, Progress | None]:
    run_id = _payload_int(job, "run_id")
    run = rules_repo.get_run(conn, run_id) if run_id is not None else None
    if run is None:
        return "Apply or undo of a ruleset", None
    if run.kind == "undo" and run.undoes_run_id is not None:
        applied = rules_repo.get_run(conn, run.undoes_run_id)
        info = rules_repo.get_info(conn, applied.ruleset_id) if applied else None
        total = applied.rows_changed if applied else None
        title = f"Undo of version {info.version}" if info else "Undo of a ruleset"
    else:
        preview = rules_repo.get_run(conn, run.dry_run_id) if run.dry_run_id is not None else None
        info = rules_repo.get_info(conn, run.ruleset_id)
        total = preview.rows_seen if preview else None
        title = f"Apply version {info.version}" if info else "Apply a ruleset"
    return title, Progress(run.rows_seen, total, "transactions")


def _steps(job: repo.Job, label: str, hooks: list[Callable[[Connection, int], bool]]) -> tuple[str, Progress]:
    import_id = _payload_int(job, "import_id")
    done = len(hooks) if job.state == "succeeded" else _steps_done(job)
    return (f"{label} {import_id}" if import_id is not None else label), Progress(done, len(hooks), "steps")


def _describe(conn: Connection, job: repo.Job) -> tuple[str, Progress | None]:
    if job.job_type == rules_apply.JOB_TYPE:
        return _rules(conn, job)
    if job.job_type == after_import.JOB_TYPE:
        return _steps(job, "Steps after import", imports.POST_IMPORT_HOOKS)
    if job.job_type == after_import.UNDO_JOB_TYPE:
        return _steps(job, "Steps after undoing import", imports.POST_UNDO_HOOKS)
    if job.job_type == "jobs.prune":
        return "Remove finished jobs older than 30 days", None
    return job.job_type, None


def _view(conn: Connection, job: repo.Job) -> View:
    title, progress = _describe(conn, job)
    return View(job, KINDS.get(job.job_type, job.job_type), title, progress,
                cancellable=job.state == "queued" or (job.state == "running" and not job.cancel_requested),
                retryable=job.state in ("dead", "cancelled") and job.job_type not in _NOT_RETRYABLE)


def overview(conn: Connection, state: str | None = None, kind: str | None = None, limit: int = 50) -> Overview:
    counts = {s: 0 for s in repo.STATES} | repo.count_by_state(conn)
    counts = {"all": sum(counts.values())} | counts
    jobs = repo.list_jobs(conn, state=state, job_type=kind, limit=limit)
    return Overview(counts, [_view(conn, j) for j in jobs], service.is_running())


def _text(e: repo.Event) -> str:
    if e.event == "claimed":
        return f"Started, try {e.attempt}"
    if e.event in _EVENTS:
        return _EVENTS[e.event]
    if e.event in _TAKEN_BACK:
        return f"{_TAKEN_BACK[e.event]}; " + ("gave up" if e.to_state == "dead" else "will try again")
    return e.event


def detail(conn: Connection, job_id: int) -> tuple[View, list[EventView]]:
    job = repo.get(conn, job_id)
    if job is None:
        raise JobError("job_not_found", "There is no such job.")
    return _view(conn, job), [EventView(e.at, e.event, _text(e), e.to_state, e.attempt) for e in repo.events(conn, job_id)]


def cancel(conn: Connection, job_id: int) -> tuple[View, list[EventView]]:
    """A waiting job stops at once; a running one is asked to stop and does so between its chunks."""
    view, _ = detail(conn, job_id)
    if view.job.state not in ("queued", "running"):
        raise JobError("job_finished", "This job has already finished.")
    service.cancel(conn, job_id)
    return detail(conn, job_id)


def retry(conn: Connection, job_id: int) -> tuple[View, list[EventView]]:
    view, _ = detail(conn, job_id)
    if view.job.job_type in _NOT_RETRYABLE and view.job.state in ("dead", "cancelled"):
        raise JobError("job_not_retryable", "Resume this run on the Rules page instead.")
    if not view.retryable:
        raise JobError("job_not_retryable", "Only a job that gave up or was stopped can be tried again.")
    try:
        service.retry(conn, job_id)
    except repo.KeyInUse:
        raise JobError("key_in_use", "Another job for the same work is already waiting or running.") from None
    return detail(conn, job_id)


def _schedule(s: sched_repo.Schedule) -> ScheduleView:
    title, about = _SCHEDULES.get(s.job_type, (s.name, ""))
    return ScheduleView(s, title, about)


def schedules(conn: Connection) -> list[ScheduleView]:
    return [_schedule(s) for s in sched_repo.list_schedules(conn)]


def set_schedule_enabled(conn: Connection, schedule_id: int, enabled: bool) -> ScheduleView:
    s = sched_repo.set_enabled(conn, schedule_id, enabled)
    if s is None:
        raise JobError("schedule_not_found", "There is no such schedule.")
    return _schedule(s)
