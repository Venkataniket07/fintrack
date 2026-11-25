"""The worker runtime: handlers, the context a handler works through, and threads that claim and run jobs.

A handler is a function of a `Context`. It does its work in chunks (`ctx.chunk`): each commits the chunk's effects and the
checkpoint together with a check that the job is still held, so a worker that lost its lease changes nothing, and a
retry carries on after the last committed chunk. Between chunks it calls `ctx.check()`, which is where a cancel or a
shutdown is noticed. Delivery is at least once: a handler must be safe to run again.

What a worker does with the outcome: finished -> succeeded; `Cancelled` -> cancelled; `Stopped` (the app is closing) ->
handed back with the attempt refunded; `PermanentError` -> dead; `RetryableError` or anything else -> back to the queue
when the retry policy gives a time, otherwise dead. A failure is recorded as the exception's class name, never its text.
Time comes from a `Clock`, so tests move it by hand.
"""

import json
import logging
import random
import threading
import time
import uuid
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from app import config
from app.repo import jobs as repo
from app.services import schedules
from app.repo.db import Connection, connect, transaction
from app.repo.jobs import Job, LeaseLost

log = logging.getLogger(__name__)


class RetryableError(Exception):
    """The attempt failed for a reason that may pass (a busy database, a step that can be repeated)."""


class PermanentError(Exception):
    """The job cannot succeed however often it is tried: it is dead at once."""


class Cancelled(Exception):
    """Raised by `ctx.check()` when someone asked the job to stop. Chunks already committed are kept."""


class Stopped(Exception):
    """Raised by `ctx.check()` when the app is closing: the job goes back to the queue, its attempt refunded."""


class Clock:
    """The time, UTC. Tests replace it."""

    def now(self) -> datetime:
        return datetime.now(UTC)


@dataclass
class ManualClock(Clock):
    """A clock that moves only when told to."""

    moment: datetime = field(default_factory=lambda: datetime(2026, 1, 1, tzinfo=UTC))

    def now(self) -> datetime:
        return self.moment

    def advance(self, seconds: float) -> None:
        self.moment += timedelta(seconds=seconds)


class Context:
    """What a handler works through. One per run, on the worker's own connection."""

    def __init__(self, conn: Connection, job: Job, clock: Clock, lease_seconds: float, stopping: threading.Event) -> None:
        self.conn = conn
        self.job = job
        self._clock = clock
        self._lease = lease_seconds
        self._stopping = stopping
        self._checkpoint: dict[str, object] = json.loads(job.checkpoint) if job.checkpoint else {}

    @property
    def payload(self) -> dict[str, object]:
        return json.loads(self.job.payload)

    @property
    def checkpoint(self) -> dict[str, object]:
        """What the last committed chunk saved; empty on a first run."""
        return dict(self._checkpoint)

    def now(self) -> datetime:
        return self._clock.now()

    @property
    def attempt(self) -> int:
        return self.job.attempts

    def _beat(self) -> str:
        now = repo.stamp(self._clock.now())
        repo.heartbeat(self.conn, self.job.id, self.job.lease_token, now, repo.plus(now, self._lease))
        return now

    def check(self) -> None:
        """Between chunks: shows the worker is alive and moves the lease on, then raises LeaseLost if the job was taken
        over, Cancelled if it was asked to stop, Stopped if the app is closing."""
        with transaction(self.conn):
            self._beat()
        current = repo.get(self.conn, self.job.id)
        if current is None or current.state != "running" or current.lease_token != self.job.lease_token:
            raise LeaseLost(f"job {self.job.id} is not held under lease {self.job.lease_token}")
        if current.cancel_requested:
            raise Cancelled()
        if self._stopping.is_set():
            raise Stopped()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """A transaction for the job's own writes. The lease is checked first, in the same transaction, so if it was lost
        nothing in it is committed."""
        with transaction(self.conn):
            self._beat()
            yield

    @contextmanager
    def chunk(self, checkpoint: Mapping[str, object] | None = None) -> Iterator[None]:
        """One committed unit of work: the lease check, whatever the block writes, and the new checkpoint, all in one
        transaction. A retry resumes after the last chunk that committed."""
        with self.transaction():
            yield
            if checkpoint is not None:
                self.save(checkpoint)
        if checkpoint is not None:
            self._checkpoint = dict(checkpoint)

    def save(self, checkpoint: Mapping[str, object]) -> None:
        """Save the checkpoint inside the transaction the caller already has (`ctx.transaction()`), for a handler that
        learns what to save only from the work itself."""
        repo.save_checkpoint(self.conn, self.job.id, self.job.lease_token, dict(checkpoint), repo.stamp(self._clock.now()))


Handler = Callable[[Context], None]
HANDLERS: dict[str, Handler] = {}


def register(job_type: str) -> Callable[[Handler], Handler]:
    """Name the handler for a kind of job. A job of a kind nobody registered is never claimed."""
    def add(handler: Handler) -> Handler:
        HANDLERS[job_type] = handler
        return handler
    return add


def no_retry(job: Job, now: datetime) -> datetime | None:
    """A retry policy under which a failed attempt is the last."""
    return None


BACKOFF_BASE_SECONDS = 5.0
BACKOFF_CAP_SECONDS = 300.0


def backoff(job: Job, now: datetime, *, rng: random.Random | None = None) -> datetime:
    """When a failed attempt runs again: 5 s, doubling with each attempt, never more than 5 minutes. The jitter takes
    off up to half, so jobs that failed together do not come back together. The queue stops retrying at `max_attempts`."""
    wait = min(BACKOFF_CAP_SECONDS, BACKOFF_BASE_SECONDS * 2 ** max(0, job.attempts - 1))
    return now + timedelta(seconds=(rng or random).uniform(wait / 2, wait))


class Runtime:
    def __init__(self, *, connect_fn: Callable[[], Connection] = connect, handlers: Mapping[str, Handler] | None = None,
                 clock: Clock | None = None, workers: int = config.JOB_WORKERS, lease_seconds: float = config.JOB_LEASE_SECONDS,
                 poll_seconds: float = config.JOB_POLL_SECONDS, retry_at: Callable[[Job, datetime], datetime | None] = backoff,
                 reap_seconds: float = config.JOB_REAP_SECONDS, schedule_seconds: float = config.JOB_SCHEDULE_SECONDS,
                 boot_id: str | None = None) -> None:
        self._connect = connect_fn
        self.handlers: Mapping[str, Handler] = HANDLERS if handlers is None else handlers
        self.clock = clock or Clock()
        self.workers = workers
        self.lease_seconds = lease_seconds
        self.poll_seconds = poll_seconds
        self.retry_at = retry_at
        self.reap_seconds = reap_seconds
        self.schedule_seconds = schedule_seconds
        self.boot_id = boot_id or uuid.uuid4().hex
        self.stopping = threading.Event()
        self._wake = threading.Event()
        self._threads: list[threading.Thread] = []

    def owner(self, worker: str) -> str:
        return f"{self.boot_id}:{worker}"

    def run_one(self, conn: Connection, worker: str = "w0") -> Job | None:
        """Claim the next due job of a kind that has a handler and run it to an outcome. The job as it ends up, or None
        when nothing was due. Never raises for a failure in the handler."""
        now = repo.stamp(self.clock.now())
        job = repo.claim(conn, self.owner(worker), now, repo.plus(now, self.lease_seconds), tuple(self.handlers))
        if job is None:
            return None
        ctx = Context(conn, job, self.clock, self.lease_seconds, self.stopping)
        try:
            self.handlers[job.job_type](ctx)
            self._finish(lambda t: repo.succeed(conn, job.id, job.lease_token, t))
        except LeaseLost:
            log.warning("job %s (%s) lost its lease; its work was not committed", job.id, job.job_type)
        except Cancelled:
            self._finish(lambda t: repo.acknowledge_cancel(conn, job.id, job.lease_token, t))
        except Stopped:
            self._finish(lambda t: repo.release(conn, job.id, job.lease_token, t))
        except PermanentError as e:
            log.error("job %s (%s) failed for good: %s", job.id, job.job_type, type(e).__name__)
            self._finish(lambda t: repo.fail(conn, job.id, job.lease_token, t, type(e).__name__, retry_at=None))
        except Exception as e:
            log.exception("job %s (%s) failed on attempt %s", job.id, job.job_type, job.attempts)
            when = self.retry_at(job, self.clock.now())
            self._finish(lambda t: repo.fail(conn, job.id, job.lease_token, t, type(e).__name__,
                                             retry_at=repo.stamp(when) if when else None))
        return repo.get(conn, job.id)

    def _finish(self, write: Callable[[str], Job]) -> None:
        try:
            write(repo.stamp(self.clock.now()))
        except LeaseLost:
            log.warning("a job was taken over before its outcome could be recorded")

    # threads

    def reap(self, conn: Connection) -> list[tuple[int, str]]:
        """Take back jobs whose lease ran out (their worker died or stalled). (job id, new state) for each."""
        return repo.reap(conn, repo.stamp(self.clock.now()))

    def recover(self, conn: Connection) -> list[tuple[int, str]]:
        """At startup: take back every job a previous start left running, whatever its lease says; this start's own
        workers are left alone."""
        return repo.recover(conn, repo.stamp(self.clock.now()), f"{self.boot_id}:")

    def tick(self, conn: Connection) -> list[tuple[str, int]]:
        """Add the jobs that schedules call for now. (schedule name, job id) for each."""
        added = schedules.tick(conn, self.clock.now(), tuple(self.handlers))
        if added:
            self.wake()
        return added

    def start(self) -> None:
        if self._threads or not self.handlers:
            return
        self.stopping.clear()
        conn = self._connect()
        try:
            for job_id, state in self.recover(conn):
                log.warning("job %s was left running by a previous start; it is now %s", job_id, state)
            self.tick(conn)  # what came due while the app was not running is handled once, under each schedule's policy
        finally:
            conn.close()
        for n in range(self.workers):
            t = threading.Thread(target=self._loop, args=(n,), name=f"jobs-w{n}", daemon=True)
            self._threads.append(t)
            t.start()

    def wake(self) -> None:
        """New work: a worker that is waiting looks now instead of at its next poll."""
        self._wake.set()

    def _loop(self, n: int) -> None:
        conn = self._connect()
        next_reap = next_tick = time.monotonic()
        try:
            while not self.stopping.is_set():
                try:
                    if n == 0 and time.monotonic() >= next_reap:
                        next_reap = time.monotonic() + self.reap_seconds
                        for job_id, state in self.reap(conn):
                            log.warning("job %s lost its worker; it is now %s", job_id, state)
                    if n == 0 and time.monotonic() >= next_tick:
                        next_tick = time.monotonic() + self.schedule_seconds
                        self.tick(conn)
                    job = self.run_one(conn, f"w{n}")
                except Exception:
                    log.exception("a job worker could not reach the queue")
                    job = None
                if job is None:
                    self._wake.wait(self.poll_seconds)
                    self._wake.clear()
        finally:
            conn.close()

    def stop(self, grace_seconds: float = 10.0) -> list[str]:
        """Ask the workers to finish: a running handler stops at its next `ctx.check()` and its job is handed back. Waits
        up to `grace_seconds` in all; the names of workers still busy after that (their leases run out on their own)."""
        self.stopping.set()
        self._wake.set()
        deadline = time.monotonic() + grace_seconds
        for t in self._threads:
            t.join(max(0.0, deadline - time.monotonic()))
        busy = [t.name for t in self._threads if t.is_alive()]
        if busy:
            log.warning("job workers still busy after %.0f s: %s; their leases will run out", grace_seconds, ", ".join(busy))
        self._threads = [t for t in self._threads if t.is_alive()]
        return busy


_runtime: Runtime | None = None


def start(**kw: object) -> Runtime | None:
    """Start the workers, if any handler is registered; otherwise there is nothing to run and no thread is made."""
    global _runtime
    rt = Runtime(**kw)  # type: ignore[arg-type]
    if not rt.handlers:
        return None
    rt.start()
    _runtime = rt
    return rt


def stop(grace_seconds: float = 10.0) -> list[str]:
    global _runtime
    rt, _runtime = _runtime, None
    return rt.stop(grace_seconds) if rt else []


def is_running() -> bool:
    """Whether this process is running job workers."""
    return _runtime is not None


def enqueue(conn: Connection, job_type: str, payload: dict[str, object] | None = None, *, key: str | None = None,
            delay_seconds: float = 0, priority: int = 0, max_attempts: int = 3, clock: Clock | None = None) -> tuple[Job, bool]:
    """Add a job and wake a waiting worker. (the job, whether it was just made): a key that a waiting or running job
    already has returns that one."""
    now = repo.stamp((clock or (_runtime.clock if _runtime else Clock())).now())
    job, created = repo.enqueue(conn, job_type, payload, now=now, run_after=repo.plus(now, delay_seconds) if delay_seconds else None,
                                priority=priority, max_attempts=max_attempts, idempotency_key=key)
    if created and _runtime is not None:
        _runtime.wake()
    return job, created


def _now(clock: Clock | None) -> str:
    return repo.stamp((clock or (_runtime.clock if _runtime else Clock())).now())


def cancel(conn: Connection, job_id: int, *, clock: Clock | None = None) -> Job | None:
    """A waiting job is cancelled at once; a running one is asked to stop and does so at its next `ctx.check()`. None when
    there is no such job."""
    return repo.cancel(conn, job_id, _now(clock))


def retry(conn: Connection, job_id: int, *, clock: Clock | None = None) -> Job | None:
    """Put a dead or cancelled job back in the queue with its attempts reset. None when there is no such job or it is
    in another state. Raises `repo.KeyInUse` when another job with the same key is waiting or running."""
    job = repo.retry(conn, job_id, _now(clock))
    if job is not None and _runtime is not None:
        _runtime.wake()
    return job
