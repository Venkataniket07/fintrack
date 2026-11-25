from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.api.deps import Conn
from app.services import jobs_view as service
from app.services.jobs_view import EventView, JobError, ScheduleView, View

router = APIRouter(prefix="/api/jobs", tags=["jobs"])

_STATUS = {"job_not_found": 404, "schedule_not_found": 404, "job_finished": 409, "job_not_retryable": 409, "key_in_use": 409}
MAX_LIMIT = 200


class ProgressOut(BaseModel):
    done: int
    total: int | None  # null when it is not known
    unit: str


class JobOut(BaseModel):
    id: int
    job_type: str
    kind: str  # the job type in words
    title: str  # what this one is for, made from what its payload points at; the payload itself is never shown
    state: str  # queued | running | succeeded | cancelled | dead
    attempts: int
    max_attempts: int
    run_after: str  # a waiting job that has failed is not due before this
    created_at: str
    started_at: str | None
    finished_at: str | None
    last_error: str | None  # the kind of failure, never its text
    cancel_requested: bool
    progress: ProgressOut | None
    cancellable: bool
    retryable: bool  # false for a rules job: its run is resumed on the Rules page


class EventOut(BaseModel):
    at: str
    event: str
    text: str
    to_state: str
    attempt: int


class CountsOut(BaseModel):
    all: int
    queued: int
    running: int
    succeeded: int
    cancelled: int
    dead: int


class ListOut(BaseModel):
    counts: CountsOut  # not cut by the filters
    jobs: list[JobOut]  # newest first
    running: bool  # whether this process is running job workers


class DetailOut(BaseModel):
    job: JobOut
    events: list[EventOut]


class ScheduleOut(BaseModel):
    id: int
    name: str
    title: str
    about: str
    job_type: str
    kind: str  # interval | daily_at
    interval_seconds: int | None
    daily_at: str | None  # HH:MM, UTC
    catch_up: str  # skip | run_once | run_bounded
    enabled: bool
    next_run_at: str
    last_run_at: str | None


class SchedulesOut(BaseModel):
    schedules: list[ScheduleOut]


class EnabledIn(BaseModel):
    enabled: bool


@contextmanager
def _refusals() -> Iterator[None]:
    try:
        yield
    except JobError as e:
        raise HTTPException(status_code=_STATUS[e.code], detail={"code": e.code, "message": str(e)}) from None


def _job(v: View) -> JobOut:
    j = v.job
    progress = ProgressOut(done=v.progress.done, total=v.progress.total, unit=v.progress.unit) if v.progress else None
    return JobOut(id=j.id, job_type=j.job_type, kind=v.kind, title=v.title, state=j.state, attempts=j.attempts,
                  max_attempts=j.max_attempts, run_after=j.run_after, created_at=j.created_at, started_at=j.started_at,
                  finished_at=j.finished_at, last_error=j.last_error, cancel_requested=j.cancel_requested, progress=progress,
                  cancellable=v.cancellable, retryable=v.retryable)


def _detail(pair: tuple[View, list[EventView]]) -> DetailOut:
    view, events = pair
    return DetailOut(job=_job(view), events=[EventOut(at=e.at, event=e.event, text=e.text, to_state=e.to_state, attempt=e.attempt)
                                             for e in events])


def _schedule(v: ScheduleView) -> ScheduleOut:
    s = v.schedule
    return ScheduleOut(id=s.id, name=s.name, title=v.title, about=v.about, job_type=s.job_type, kind=s.kind,
                       interval_seconds=s.interval_seconds, daily_at=s.daily_at, catch_up=s.catch_up, enabled=s.enabled,
                       next_run_at=s.next_run_at, last_run_at=s.last_run_at)


@router.get("", response_model=ListOut)
def list_jobs(conn: Conn, state: Literal["queued", "running", "succeeded", "cancelled", "dead"] | None = None,
              kind: Annotated[str | None, Query(max_length=64)] = None,
              limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 50) -> ListOut:
    o = service.overview(conn, state, kind, limit)
    return ListOut(counts=CountsOut(**o.counts), jobs=[_job(v) for v in o.jobs], running=o.running)


# before `/{job_id}`, which it would otherwise be read as
@router.get("/schedules", response_model=SchedulesOut)
def list_schedules(conn: Conn) -> SchedulesOut:
    return SchedulesOut(schedules=[_schedule(v) for v in service.schedules(conn)])


@router.put("/schedules/{schedule_id}", response_model=ScheduleOut)
def switch_schedule(schedule_id: int, body: EnabledIn, conn: Conn) -> ScheduleOut:
    with _refusals():
        return _schedule(service.set_schedule_enabled(conn, schedule_id, body.enabled))


@router.get("/{job_id}", response_model=DetailOut)
def get_job(job_id: int, conn: Conn) -> DetailOut:
    with _refusals():
        return _detail(service.detail(conn, job_id))


@router.post("/{job_id}/cancel", response_model=DetailOut)
def cancel_job(job_id: int, conn: Conn) -> DetailOut:
    with _refusals():
        return _detail(service.cancel(conn, job_id))


@router.post("/{job_id}/retry", response_model=DetailOut)
def retry_job(job_id: int, conn: Conn) -> DetailOut:
    with _refusals():
        return _detail(service.retry(conn, job_id))
