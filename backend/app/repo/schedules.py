"""The SQL of the schedule table (migration 022): work that repeats. Only reads and compare-and-set writes; the maths of
when the next slot is, and the rules for slots that were missed, are in `services/schedules.py`."""

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from app.repo.db import transaction


@dataclass(frozen=True)
class Schedule:
    id: int
    name: str
    job_type: str
    payload: str  # JSON object
    kind: str  # interval | daily_at
    interval_seconds: int | None
    daily_at: str | None  # HH:MM, UTC
    catch_up: str  # skip | run_once | run_bounded
    catch_up_limit: int
    enabled: bool
    next_run_at: str
    last_run_at: str | None
    created_at: str


_COLS = ("id, name, job_type, payload, kind, interval_seconds, daily_at, catch_up, catch_up_limit, enabled, next_run_at,"
         " last_run_at, created_at")


def _schedule(r: Sequence[object]) -> Schedule:
    return Schedule(*r[:9], bool(r[9]), *r[10:])  # type: ignore[arg-type]


def get(conn: sqlite3.Connection, schedule_id: int) -> Schedule | None:
    row = conn.execute(f"SELECT {_COLS} FROM schedule WHERE id = ?", (schedule_id,)).fetchone()
    return _schedule(row) if row else None


def get_by_name(conn: sqlite3.Connection, name: str) -> Schedule | None:
    row = conn.execute(f"SELECT {_COLS} FROM schedule WHERE name = ?", (name,)).fetchone()
    return _schedule(row) if row else None


def list_schedules(conn: sqlite3.Connection) -> list[Schedule]:
    return [_schedule(r) for r in conn.execute(f"SELECT {_COLS} FROM schedule ORDER BY name")]


def add(conn: sqlite3.Connection, name: str, job_type: str, *, kind: str, interval_seconds: int | None = None,
        daily_at: str | None = None, next_run_at: str, now: str, catch_up: str = "run_once", catch_up_limit: int = 3,
        payload: dict[str, object] | None = None) -> tuple[Schedule, bool]:
    """(the schedule, whether it was just made). A name that exists returns that schedule unchanged."""
    with transaction(conn):
        made = conn.execute(
            "INSERT OR IGNORE INTO schedule (name, job_type, payload, kind, interval_seconds, daily_at, catch_up,"
            " catch_up_limit, next_run_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (name, job_type, json.dumps(payload or {}, sort_keys=True), kind, interval_seconds, daily_at, catch_up,
             catch_up_limit, next_run_at, now)).rowcount == 1
        found = get_by_name(conn, name)
        assert found is not None
        return found, made


def due(conn: sqlite3.Connection, now: str, job_types: Sequence[str]) -> list[Schedule]:
    """Enabled schedules of the given kinds of job whose next slot has come, the one waiting longest first."""
    if not job_types:
        return []
    marks = ",".join("?" * len(job_types))
    return [_schedule(r) for r in conn.execute(
        f"SELECT {_COLS} FROM schedule WHERE enabled = 1 AND next_run_at <= ? AND job_type IN ({marks})"
        " ORDER BY next_run_at, id", (now, *job_types))]


def advance(conn: sqlite3.Connection, schedule_id: int, expected_next: str, new_next: str) -> bool:
    """Move the schedule past the slots just handled. It only succeeds if `next_run_at` is still what the caller read,
    so of two ticks that read the same slot, one wins; that is what stops a slot being run twice."""
    return conn.execute("UPDATE schedule SET next_run_at = ? WHERE id = ? AND next_run_at = ?",
                        (new_next, schedule_id, expected_next)).rowcount == 1


def mark_ran(conn: sqlite3.Connection, schedule_id: int, now: str) -> None:
    conn.execute("UPDATE schedule SET last_run_at = ? WHERE id = ?", (now, schedule_id))


def has_unfinished_job(conn: sqlite3.Connection, schedule_id: int) -> bool:
    """Whether a job this schedule made is still waiting or running (its keys start with `schedule:<id>:`)."""
    return conn.execute("SELECT 1 FROM job WHERE idempotency_key LIKE ? AND state IN ('queued', 'running') LIMIT 1",
                        (f"schedule:{schedule_id}:%",)).fetchone() is not None


def set_enabled(conn: sqlite3.Connection, schedule_id: int, enabled: bool) -> Schedule | None:
    conn.execute("UPDATE schedule SET enabled = ? WHERE id = ?", (int(enabled), schedule_id))
    return get(conn, schedule_id)
