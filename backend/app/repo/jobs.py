"""The job queue's SQL: enqueue, claim, the worker's fenced writes, and every state change.

No clock and no policy here. A caller passes `now` as a `stamp()` string (one fixed form, so times compare as text) and
decides when a lease ends and when a retry is due. Every change of state is one guarded UPDATE that names the state it
expects, so one that no longer applies matches no row, and writes a `job_event` in the same transaction.

A worker's writes carry the lease token it was given at the claim. Each one fails with `LeaseLost` once the job has
been taken over, so a worker that was suspended and woke up after its lease ended can change nothing.
"""

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.repo.db import transaction

STATES = ("queued", "running", "succeeded", "cancelled", "dead")
FINAL = ("succeeded", "cancelled", "dead")


class LeaseLost(Exception):
    """The job is no longer held under this lease: it finished, was cancelled, expired or was taken over."""


class KeyInUse(Exception):
    """Another job with the same idempotency key is waiting or running."""


def stamp(moment: datetime) -> str:
    """The one form job times are stored in: UTC, microseconds, so that text order is time order."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f") + "+00:00"


def plus(now: str, seconds: float) -> str:
    return stamp(datetime.fromisoformat(now) + timedelta(seconds=seconds))


@dataclass(frozen=True)
class Job:
    id: int
    job_type: str
    state: str
    payload: str  # JSON object
    checkpoint: str | None  # JSON, what a handler needs to carry on after its last committed chunk
    priority: int
    run_after: str
    attempts: int
    max_attempts: int
    idempotency_key: str | None
    lease_owner: str | None
    lease_token: int
    lease_expires_at: str | None
    heartbeat_at: str | None
    cancel_requested: bool
    last_error: str | None  # the kind of failure, never its text
    created_at: str
    started_at: str | None
    finished_at: str | None


@dataclass(frozen=True)
class Event:
    id: int
    job_id: int
    at: str
    event: str
    from_state: str | None
    to_state: str
    attempt: int
    detail: str | None


_COLS = ("id, job_type, state, payload, checkpoint, priority, run_after, attempts, max_attempts, idempotency_key,"
         " lease_owner, lease_token, lease_expires_at, heartbeat_at, cancel_requested, last_error, created_at,"
         " started_at, finished_at")


def _job(r: Sequence[object]) -> Job:
    return Job(*r[:14], bool(r[14]), *r[15:])  # type: ignore[arg-type]


def get(conn: sqlite3.Connection, job_id: int) -> Job | None:
    row = conn.execute(f"SELECT {_COLS} FROM job WHERE id = ?", (job_id,)).fetchone()
    return _job(row) if row else None


def active_by_key(conn: sqlite3.Connection, key: str) -> Job | None:
    """The waiting or running job that holds this idempotency key, if any."""
    row = conn.execute(f"SELECT {_COLS} FROM job WHERE idempotency_key = ? AND state IN ('queued', 'running')", (key,)).fetchone()
    return _job(row) if row else None


def list_jobs(conn: sqlite3.Connection, state: str | None = None, limit: int = 100, job_type: str | None = None) -> list[Job]:
    """Newest first."""
    where, args = [], []
    for column, value in (("state", state), ("job_type", job_type)):
        if value is not None:
            where.append(f"{column} = ?")
            args.append(value)
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    return [_job(r) for r in conn.execute(f"SELECT {_COLS} FROM job {clause} ORDER BY id DESC LIMIT ?", (*args, limit))]


def count_by_state(conn: sqlite3.Connection) -> dict[str, int]:
    return {s: n for s, n in conn.execute("SELECT state, count(*) FROM job GROUP BY state")}


def events(conn: sqlite3.Connection, job_id: int) -> list[Event]:
    return [Event(*r) for r in conn.execute(
        "SELECT id, job_id, at, event, from_state, to_state, attempt, detail FROM job_event WHERE job_id = ? ORDER BY id",
        (job_id,))]


def _event(conn: sqlite3.Connection, job_id: int, now: str, event: str, from_state: str | None, to_state: str,
           attempt: int, detail: str | None = None) -> None:
    conn.execute("INSERT INTO job_event (job_id, at, event, from_state, to_state, attempt, detail) VALUES (?, ?, ?, ?, ?, ?, ?)",
                 (job_id, now, event, from_state, to_state, attempt, detail))


def enqueue(conn: sqlite3.Connection, job_type: str, payload: dict[str, object] | None = None, *, now: str,
            run_after: str | None = None, priority: int = 0, max_attempts: int = 3,
            idempotency_key: str | None = None) -> tuple[Job, bool]:
    """(the job, whether it was just made). A key that a waiting or running job already has returns that job and adds
    nothing; the write lock is taken first, so two callers cannot both add it."""
    with transaction(conn):
        if idempotency_key is not None:
            row = conn.execute(f"SELECT {_COLS} FROM job WHERE idempotency_key = ? AND state IN ('queued', 'running')",
                               (idempotency_key,)).fetchone()
            if row:
                return _job(row), False
        job_id = conn.execute(
            "INSERT INTO job (job_type, state, payload, priority, run_after, max_attempts, idempotency_key, created_at)"
            " VALUES (?, 'queued', ?, ?, ?, ?, ?, ?)",
            (job_type, json.dumps(payload or {}, sort_keys=True), priority, run_after or now, max_attempts,
             idempotency_key, now)).lastrowid
        assert job_id is not None
        _event(conn, job_id, now, "enqueued", None, "queued", 0)
        job = get(conn, job_id)
        assert job is not None
        return job, True


def claim(conn: sqlite3.Connection, owner: str, now: str, lease_expires_at: str,
          job_types: Sequence[str] | None = None) -> Job | None:
    """The next due job, now running under a new lease for `owner`; None when nothing is due. One statement under the
    write lock, so two workers never get the same job. Higher priority first, then the earliest due, then the oldest."""
    types, args = "", ()
    if job_types is not None:
        if not job_types:
            return None
        types, args = f" AND job_type IN ({','.join('?' * len(job_types))})", tuple(job_types)
    with transaction(conn):
        row = conn.execute(
            "UPDATE job SET state = 'running', lease_owner = ?, lease_token = lease_token + 1, lease_expires_at = ?,"
            " heartbeat_at = ?, attempts = attempts + 1, started_at = COALESCE(started_at, ?) WHERE id = ("
            " SELECT id FROM job WHERE state = 'queued' AND run_after <= ? AND attempts < max_attempts" + types +
            " ORDER BY priority DESC, run_after, id LIMIT 1)"
            f" RETURNING {_COLS}", (owner, lease_expires_at, now, now, now, *args)).fetchone()
        if row is None:
            return None
        job = _job(row)
        _event(conn, job.id, now, "claimed", "queued", "running", job.attempts, owner[:200])
        return job


# What a worker does with the lease it holds. Each is guarded by the job, the state and the token.


def check_lease(conn: sqlite3.Connection, job_id: int, token: int, now: str) -> None:
    """Called first in every transaction a worker makes for its job, so the effects of a worker that lost its lease are
    rolled back with the rest. Raises LeaseLost; otherwise records that the worker is alive."""
    if conn.execute("UPDATE job SET heartbeat_at = ? WHERE id = ? AND state = 'running' AND lease_token = ?",
                    (now, job_id, token)).rowcount == 0:
        raise LeaseLost(f"job {job_id} is not held under lease {token}")


def heartbeat(conn: sqlite3.Connection, job_id: int, token: int, now: str, lease_expires_at: str) -> None:
    """Show the worker is alive and move the end of its lease on. Fenced by the token, not by the time: a worker whose
    lease ran out but was not taken over keeps the job."""
    if conn.execute("UPDATE job SET heartbeat_at = ?, lease_expires_at = ? WHERE id = ? AND state = 'running'"
                    " AND lease_token = ?", (now, lease_expires_at, job_id, token)).rowcount == 0:
        raise LeaseLost(f"job {job_id} is not held under lease {token}")


def save_checkpoint(conn: sqlite3.Connection, job_id: int, token: int, checkpoint: dict[str, object], now: str) -> None:
    """Replace the checkpoint. Meant to run in the same transaction as the chunk's own writes, so the two stand or fall
    together; it is the fenced write that makes a late worker's chunk fail."""
    if conn.execute("UPDATE job SET checkpoint = ?, heartbeat_at = ? WHERE id = ? AND state = 'running'"
                    " AND lease_token = ?", (json.dumps(checkpoint, sort_keys=True), now, job_id, token)).rowcount == 0:
        raise LeaseLost(f"job {job_id} is not held under lease {token}")


def _leave(conn: sqlite3.Connection, job_id: int, token: int | None, now: str, event: str, to_state: str, *,
           run_after: str | None = None, refund: bool = False, error: str | None = None, lease_expires_before: str | None = None,
           owner_not_prefix: str | None = None) -> Job | None:
    """Move a running job out of `running`, as a worker does with its token or as the reaper does without one. A
    cancel that was asked for wins over going back to the queue or being given up on."""
    with transaction(conn):
        where = "id = ? AND state = 'running'"
        args: list[object] = [job_id]
        if token is not None:
            where, args = where + " AND lease_token = ?", [*args, token]
        if lease_expires_before is not None:
            where, args = where + " AND lease_expires_at < ?", [*args, lease_expires_before]
        if owner_not_prefix is not None:
            where, args = where + " AND lease_owner NOT LIKE ? ESCAPE '\\'", [*args, owner_not_prefix + "%"]
        row = conn.execute(f"SELECT {_COLS} FROM job WHERE {where}", args).fetchone()
        if row is None:
            return None
        before = _job(row)
        target = "cancelled" if before.cancel_requested and to_state in ("queued", "dead") else to_state
        if target == "queued" and refund:
            attempts = before.attempts - 1
        else:
            attempts = before.attempts
        done = now if target in FINAL else None
        conn.execute(
            "UPDATE job SET state = ?, attempts = ?, run_after = ?, lease_owner = NULL, lease_expires_at = NULL,"
            " cancel_requested = 0, last_error = ?, finished_at = ?, heartbeat_at = ? WHERE id = ? AND state = 'running'",
            (target, attempts, (run_after or before.run_after) if target == "queued" else before.run_after,
             None if target == "succeeded" else error or before.last_error, done, now, job_id))
        _event(conn, job_id, now, event if target == to_state else "cancelled", "running", target, attempts, error)
        return get(conn, job_id)


def _fenced(job: Job | None, job_id: int, token: int) -> Job:
    if job is None:
        raise LeaseLost(f"job {job_id} is not held under lease {token}")
    return job


def succeed(conn: sqlite3.Connection, job_id: int, token: int, now: str) -> Job:
    """running -> succeeded. A cancel that was asked for is moot once the work is done."""
    return _fenced(_leave(conn, job_id, token, now, "succeeded", "succeeded"), job_id, token)


def fail(conn: sqlite3.Connection, job_id: int, token: int, now: str, error: str, *, retry_at: str | None) -> Job:
    """The attempt failed. With `retry_at` and attempts left, back to the queue to run then; without, or with none left,
    dead. `error` is the kind of failure, not its text."""
    with transaction(conn):
        job = _fenced(get(conn, job_id), job_id, token)
        if job.state != "running" or job.lease_token != token:
            raise LeaseLost(f"job {job_id} is not held under lease {token}")
        again = retry_at is not None and job.attempts < job.max_attempts
        return _fenced(_leave(conn, job_id, token, now, "retry_wait" if again else "dead", "queued" if again else "dead",
                              run_after=retry_at, error=error[:200]), job_id, token)


def release(conn: sqlite3.Connection, job_id: int, token: int, now: str) -> Job:
    """A worker that is stopping hands the job back: queued at once, the attempt it was not allowed to finish refunded."""
    return _fenced(_leave(conn, job_id, token, now, "released", "queued", run_after=now, refund=True), job_id, token)


def acknowledge_cancel(conn: sqlite3.Connection, job_id: int, token: int, now: str) -> Job:
    """The handler saw the cancel request at a checkpoint and stopped: running -> cancelled."""
    with transaction(conn):
        job = _fenced(get(conn, job_id), job_id, token)
        if job.state != "running" or job.lease_token != token:
            raise LeaseLost(f"job {job_id} is not held under lease {token}")
        if not job.cancel_requested:
            return job
        return _fenced(_leave(conn, job_id, token, now, "cancelled", "cancelled"), job_id, token)


# What is done to a job from outside the worker.


def cancel(conn: sqlite3.Connection, job_id: int, now: str) -> Job | None:
    """queued -> cancelled at once. A running job is only asked to stop (`cancel_requested`): its handler checks between
    chunks. A finished job is left as it is. None when there is no such job."""
    with transaction(conn):
        job = get(conn, job_id)
        if job is None:
            return None
        if job.state == "queued":
            conn.execute("UPDATE job SET state = 'cancelled', finished_at = ? WHERE id = ? AND state = 'queued'", (now, job_id))
            _event(conn, job_id, now, "cancelled", "queued", "cancelled", job.attempts)
        elif job.state == "running" and not job.cancel_requested:
            conn.execute("UPDATE job SET cancel_requested = 1 WHERE id = ? AND state = 'running'", (job_id,))
            _event(conn, job_id, now, "cancel_requested", "running", "running", job.attempts)
        return get(conn, job_id)


def retry(conn: sqlite3.Connection, job_id: int, now: str) -> Job | None:
    """A job that is dead or cancelled goes back to the queue with its attempts reset. A job in any other state, or no job,
    is left alone (None). Raises KeyInUse when another job with its key is waiting or running."""
    with transaction(conn):
        job = get(conn, job_id)
        if job is None or job.state not in ("dead", "cancelled"):
            return None
        try:
            conn.execute("UPDATE job SET state = 'queued', attempts = 0, run_after = ?, finished_at = NULL, last_error = NULL,"
                         " cancel_requested = 0 WHERE id = ? AND state IN ('dead', 'cancelled')", (now, job_id))
        except sqlite3.IntegrityError as e:
            raise KeyInUse(f"another job holds the key {job.idempotency_key!r}") from e
        _event(conn, job_id, now, "retried", job.state, "queued", 0)
        return get(conn, job_id)


def _expire(conn: sqlite3.Connection, now: str, error: str, retry_at: str, *, lease_expires_before: str | None = None,
            owner_not_prefix: str | None = None) -> list[tuple[int, str]]:
    """Running jobs whose worker is gone: back to the queue, or dead with no attempt left (the attempt was counted at the
    claim, so a job that kills its process cannot come back for ever). [(id, new state)]."""
    out: list[tuple[int, str]] = []
    with transaction(conn):
        ids = [r[0] for r in conn.execute("SELECT id FROM job WHERE state = 'running' ORDER BY id")]
        for job_id in ids:
            job = get(conn, job_id)
            assert job is not None
            again = job.attempts < job.max_attempts
            left = _leave(conn, job_id, None, now, error, "queued" if again else "dead", run_after=retry_at if again else None,
                          error=error, lease_expires_before=lease_expires_before, owner_not_prefix=owner_not_prefix)
            if left is not None:
                out.append((job_id, left.state))
    return out


def reap(conn: sqlite3.Connection, now: str, retry_at: str | None = None) -> list[tuple[int, str]]:
    """Take back the jobs whose lease ended before `now`, so a worker that died or went to sleep does not hold them."""
    return _expire(conn, now, "lease_expired", retry_at or now, lease_expires_before=now)


def recover(conn: sqlite3.Connection, now: str, keep_owner_prefix: str, retry_at: str | None = None) -> list[tuple[int, str]]:
    """At startup: every running job whose owner does not begin with `keep_owner_prefix` (this start's id) belongs to a
    process that is no longer there, whatever its lease says. Only one process runs on a database at a time."""
    prefix = keep_owner_prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return _expire(conn, now, "process_ended", retry_at or now, owner_not_prefix=prefix)


def prune(conn: sqlite3.Connection, finished_before: str) -> int:
    """Delete finished jobs (and, with them, their events) that ended before the given time. How many."""
    return conn.execute("DELETE FROM job WHERE state IN ('succeeded', 'cancelled', 'dead') AND finished_at < ?",
                        (finished_before,)).rowcount
