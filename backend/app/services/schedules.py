"""Work that repeats: which slots are due, what to do about slots that were missed, and the tick that adds the jobs.

A schedule has slots `next_run_at + k * step` (step is the interval, or a day for `daily_at`, in UTC). A tick takes each
due schedule and, in one transaction, moves `next_run_at` past every slot that has come (compare-and-set, so two ticks
cannot both take the same slots) and adds the jobs the schedule's catch-up policy asks for, with the key
`schedule:<id>:<slot>`. If adding fails the move is rolled back and the slots are tried again at the next tick. The app
only runs while the owner runs it, so after downtime several slots are due at once: `skip` runs the latest only if it is
still recent, `run_once` runs one job for all of them, `run_bounded` runs the latest `catch_up_limit`. A schedule whose
previous job is still waiting or running makes no new job, so runs never pile up.
"""

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from app import config
from app.repo import jobs as jobs_repo
from app.repo import schedules as repo
from app.repo.db import Connection, transaction
from app.repo.jobs import stamp
from app.repo.schedules import Schedule

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Default:
    """A schedule the app keeps for a kind of job, made the first time a worker runtime that has a handler for it ticks."""

    name: str
    job_type: str
    kind: str
    interval_seconds: int | None = None
    daily_at: str | None = None
    catch_up: str = "run_once"
    catch_up_limit: int = 3


DEFAULTS: list[Default] = [
    Default("jobs.prune", "jobs.prune", "daily_at", daily_at="03:30"),
]


def _when(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _step(s: Schedule) -> timedelta:
    return timedelta(seconds=s.interval_seconds) if s.kind == "interval" and s.interval_seconds else timedelta(days=1)


def due_slots(s: Schedule, now: datetime) -> list[datetime]:
    """Every slot from `next_run_at` up to `now`, oldest first. Worked out, not looped over, so a long downtime on a
    short interval costs nothing; only the slots a policy can use are kept (the latest `catch_up_limit`)."""
    first, step = _when(s.next_run_at), _step(s)
    if first > now:
        return []
    count = (now - first) // step + 1
    keep = min(count, max(1, s.catch_up_limit))
    return [first + step * k for k in range(count - keep, count)]


def slot_count(s: Schedule, now: datetime) -> int:
    first = _when(s.next_run_at)
    return 0 if first > now else (now - first) // _step(s) + 1


def slots_to_run(s: Schedule, now: datetime) -> list[datetime]:
    """The slots that get a job under the schedule's catch-up policy."""
    slots = due_slots(s, now)
    if not slots:
        return []
    if s.catch_up == "run_bounded":
        return slots
    latest = slots[-1]
    if s.catch_up == "skip" and now - latest > timedelta(seconds=config.JOB_SCHEDULE_GRACE_SECONDS):
        return []
    return [latest]


def first_slot_after(kind: str, interval_seconds: int | None, daily_at: str | None, now: datetime) -> datetime:
    """Where a new schedule starts: one interval from now, or the next time of day."""
    if kind == "interval":
        assert interval_seconds
        return now + timedelta(seconds=interval_seconds)
    assert daily_at
    hour, minute = int(daily_at[:2]), int(daily_at[3:])
    today = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return today if today > now else today + timedelta(days=1)


def ensure_defaults(conn: Connection, now: datetime, job_types: Sequence[str], defaults: Sequence[Default] | None = None) -> None:
    """Make the app's own schedules for the kinds of job that have a handler. One that exists is left as it is, so a
    change made to it stays."""
    for d in DEFAULTS if defaults is None else defaults:
        if d.job_type in job_types:
            repo.add(conn, d.name, d.job_type, kind=d.kind, interval_seconds=d.interval_seconds, daily_at=d.daily_at,
                     next_run_at=stamp(first_slot_after(d.kind, d.interval_seconds, d.daily_at, now)), now=stamp(now),
                     catch_up=d.catch_up, catch_up_limit=d.catch_up_limit)


def run_slots(conn: Connection, s: Schedule, now: datetime) -> list[tuple[str, int]]:
    """Handle one due schedule in one transaction: (slot, job id) for each job added. Empty if another tick took the
    slots first."""
    first, step, n = _when(s.next_run_at), _step(s), slot_count(s, now)
    after = first + step * n
    with transaction(conn):
        if not repo.advance(conn, s.id, s.next_run_at, stamp(after)):
            return []
        if repo.has_unfinished_job(conn, s.id):
            log.info("schedule %s is not run again: its previous job has not finished", s.name)
            return []
        added: list[tuple[str, int]] = []
        for slot in slots_to_run(s, now):
            slot_stamp = stamp(slot)
            job, created = jobs_repo.enqueue(conn, s.job_type, {**_payload(s), "slot": slot_stamp}, now=stamp(now),
                                             idempotency_key=f"schedule:{s.id}:{slot_stamp}")
            if created:
                added.append((slot_stamp, job.id))
        if added:
            repo.mark_ran(conn, s.id, stamp(now))
        return added


def _payload(s: Schedule) -> dict[str, object]:
    return json.loads(s.payload)


def tick(conn: Connection, now: datetime, job_types: Sequence[str], defaults: Sequence[Default] | None = None) -> list[tuple[str, int]]:
    """Add the jobs for every schedule that is due. (schedule name, job id) for each. Called by a worker every
    `JOB_SCHEDULE_SECONDS`, and once at startup, which is where a downtime is caught up."""
    ensure_defaults(conn, now, job_types, defaults)
    out: list[tuple[str, int]] = []
    for s in repo.due(conn, stamp(now), job_types):
        out += [(s.name, job_id) for _, job_id in run_slots(conn, s, now)]
    return out
