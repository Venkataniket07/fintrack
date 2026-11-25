"""Retries with backoff, the lease reaper, recovery at startup, cancel and retry from outside, and a killed process.
All data is invented."""

import os
import random
import sqlite3
import subprocess
import sys
import textwrap
import threading
import time
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import pytest

from app.repo import jobs as repo
from app.repo.db import connect
from app.services import jobs as svc
from app.services.jobs import Context, ManualClock, RetryableError, Runtime

BACKEND = Path(__file__).resolve().parents[2]


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    conn = connect(str(tmp_path / "retry.db"))
    conn.execute("CREATE TABLE effect (job_id INTEGER, what TEXT)")
    yield conn
    conn.close()


def get(db: sqlite3.Connection, job_id: int) -> repo.Job:
    j = repo.get(db, job_id)
    assert j is not None
    return j


def wait_for(cond, timeout: float = 15.0) -> bool:  # type: ignore[no-untyped-def]
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def job_of(attempts: int, max_attempts: int = 99) -> repo.Job:
    return repo.Job(1, "demo", "running", "{}", None, 0, "", attempts, max_attempts, None, "o", 1, None, None, False, None, "", None, None)


# the retry schedule


class Top(random.Random):
    """A generator whose jitter is always the top of the range."""

    def uniform(self, a: float, b: float) -> float:
        return b


def test_the_wait_doubles_from_five_seconds_and_is_capped_at_five_minutes() -> None:
    clock = ManualClock()
    waits = [(svc.backoff(job_of(n), clock.now(), rng=Top()) - clock.now()).total_seconds() for n in range(1, 9)]
    assert waits == [5, 10, 20, 40, 80, 160, 300, 300]


def test_jitter_keeps_the_wait_between_half_and_all_of_it() -> None:
    clock = ManualClock()
    rng = random.Random(7)
    for attempts in range(1, 9):
        base = min(300, 5 * 2 ** (attempts - 1))
        for _ in range(50):
            wait = (svc.backoff(job_of(attempts), clock.now(), rng=rng) - clock.now()).total_seconds()
            assert base / 2 <= wait <= base


def test_a_failing_job_waits_longer_each_time_and_is_dead_after_its_last_attempt(db: sqlite3.Connection) -> None:
    def boom(ctx: Context) -> None:
        raise RetryableError("busy")

    clock = ManualClock()
    rt = Runtime(handlers={"demo": boom}, clock=clock)  # the default policy is the backoff
    job, _ = svc.enqueue(db, "demo", clock=clock, max_attempts=3)
    seen: list[tuple[str, float]] = []
    for _ in range(3):
        done = rt.run_one(db)
        assert done is not None
        seen.append((done.state, (datetime.fromisoformat(done.run_after) - clock.now()).total_seconds()))
        assert rt.run_one(db) is None or done.state == "dead"  # not due yet
        clock.advance(400)
    states = [s for s, _ in seen]
    assert states == ["queued", "queued", "dead"]
    assert 2.5 <= seen[0][1] <= 5 and 5 <= seen[1][1] <= 10
    final = get(db, job.id)
    assert (final.attempts, final.last_error) == (3, "RetryableError")
    assert [e.event for e in repo.events(db, job.id)] == [
        "enqueued", "claimed", "retry_wait", "claimed", "retry_wait", "claimed", "dead"]


# the reaper


def test_the_reaper_takes_back_a_job_whose_worker_is_gone(db: sqlite3.Connection) -> None:
    clock = ManualClock()
    rt = Runtime(handlers={"demo": lambda ctx: None}, clock=clock, lease_seconds=60)
    job, _ = svc.enqueue(db, "demo", clock=clock)
    now = repo.stamp(clock.now())
    repo.claim(db, "ghost:w1", now, repo.plus(now, 60))  # a worker that then died
    assert rt.reap(db) == []
    clock.advance(61)
    assert rt.reap(db) == [(job.id, "queued")]
    done = rt.run_one(db)
    assert done is not None and done.state == "succeeded" and done.attempts == 2


def test_workers_reap_while_they_wait(tmp_path: Path) -> None:
    path = str(tmp_path / "reap.db")
    conn = connect(path)
    ran: list[int] = []
    job, _ = svc.enqueue(conn, "demo")
    now = repo.stamp(Runtime(handlers={}).clock.now())
    repo.claim(conn, "ghost:w1", now, repo.plus(now, -1))  # its lease has already ended
    rt = Runtime(connect_fn=lambda: connect(path), handlers={"demo": lambda ctx: ran.append(ctx.job.id)},
                 poll_seconds=0.05, reap_seconds=0.05)
    rt.start()
    try:
        assert wait_for(lambda: ran == [job.id])
    finally:
        assert rt.stop(5) == []
        conn.close()


# recovery at startup


def test_starting_takes_back_what_a_previous_start_left_running_whatever_its_lease_says(tmp_path: Path) -> None:
    path = str(tmp_path / "recover.db")
    conn = connect(path)
    ran: list[int] = []
    job, _ = svc.enqueue(conn, "demo")
    now = repo.stamp(Runtime(handlers={}).clock.now())
    repo.claim(conn, "boot-old:w0", now, repo.plus(now, 3600))  # an hour of lease left, but its process is gone
    rt = Runtime(connect_fn=lambda: connect(path), handlers={"demo": lambda ctx: ran.append(ctx.job.id)}, poll_seconds=0.05)
    rt.start()
    try:
        assert wait_for(lambda: ran == [job.id])
    finally:
        rt.stop(5)
    done = get(conn, job.id)
    assert done.state == "succeeded" and done.attempts == 2  # the first attempt, which died, was counted
    assert "process_ended" in [e.detail for e in repo.events(conn, job.id)]
    conn.close()


def test_a_job_that_keeps_killing_its_process_is_dead_after_its_attempts(db: sqlite3.Connection) -> None:
    clock = ManualClock()
    job, _ = svc.enqueue(db, "demo", clock=clock, max_attempts=3)
    for start in range(3):
        now = repo.stamp(clock.now())
        assert repo.claim(db, f"boot-{start}:w0", now, repo.plus(now, 60)) is not None  # runs, and the process dies
        rt = Runtime(handlers={"demo": lambda ctx: None}, clock=clock, boot_id=f"boot-{start + 1}")
        rt.recover(db)  # the next start
    assert get(db, job.id).state == "dead"
    assert svc.Runtime(handlers={"demo": lambda ctx: None}, clock=clock).run_one(db) is None


def test_recovery_leaves_what_this_start_is_running_alone(db: sqlite3.Connection) -> None:
    clock = ManualClock()
    rt = Runtime(handlers={"demo": lambda ctx: None}, clock=clock, boot_id="boot-now")
    job, _ = svc.enqueue(db, "demo", clock=clock)
    now = repo.stamp(clock.now())
    repo.claim(db, rt.owner("w0"), now, repo.plus(now, 60))
    assert rt.recover(db) == []
    assert get(db, job.id).state == "running"


# cancel and retry from outside


def test_the_service_cancels_a_waiting_job_and_retries_a_dead_one(db: sqlite3.Connection) -> None:
    clock = ManualClock()
    job, _ = svc.enqueue(db, "demo", clock=clock)
    gone = svc.cancel(db, job.id, clock=clock)
    assert gone is not None and gone.state == "cancelled"
    back = svc.retry(db, job.id, clock=clock)
    assert back is not None and (back.state, back.attempts) == ("queued", 0)
    assert svc.retry(db, job.id, clock=clock) is None  # it is waiting, not dead
    assert svc.cancel(db, 999, clock=clock) is None


def test_a_cancel_asked_while_a_job_runs_stops_it_at_its_next_check(db: sqlite3.Connection) -> None:
    clock = ManualClock()
    asked = threading.Event()

    def handler(ctx: Context) -> None:
        with ctx.chunk({"done": 1}):
            ctx.conn.execute("INSERT INTO effect (job_id, what) VALUES (?, 'one')", (ctx.job.id,))
        svc.cancel(ctx.conn, ctx.job.id, clock=clock)  # a person presses Cancel
        asked.set()
        ctx.check()
        raise AssertionError("not reached")

    rt = Runtime(handlers={"demo": handler}, clock=clock)
    job, _ = svc.enqueue(db, "demo", clock=clock)
    done = rt.run_one(db)
    assert done is not None and done.id == job.id and done.state == "cancelled" and asked.is_set()


# a killed process


SCRIPT = textwrap.dedent("""
    import sys, time
    from pathlib import Path
    from app.repo.db import connect
    from app.services.jobs import Context, Runtime

    path, marker = sys.argv[1], Path(sys.argv[2])

    def handler(ctx: Context) -> None:
        with ctx.chunk({"done": 1}):
            ctx.conn.execute("INSERT INTO effect (job_id, what) VALUES (?, 'step0')", (ctx.job.id,))
        marker.write_text("chunk one committed")
        time.sleep(600)  # killed here, between two chunks

    rt = Runtime(connect_fn=lambda: connect(path), handlers={"crash.demo": handler}, poll_seconds=0.05)
    rt.start()
    time.sleep(600)
""")


def test_a_killed_process_leaves_its_job_to_the_next_start_which_finishes_it_from_its_checkpoint(tmp_path: Path) -> None:
    path = str(tmp_path / "kill.db")
    conn = connect(path)
    conn.execute("CREATE TABLE effect (job_id INTEGER, what TEXT)")
    job, _ = svc.enqueue(conn, "crash.demo")
    marker = tmp_path / "marker"
    proc = subprocess.Popen([sys.executable, "-c", SCRIPT, path, str(marker)], cwd=BACKEND,
                            env={**os.environ, "PYTHONPATH": str(BACKEND)})
    try:
        assert wait_for(marker.exists, 60)
    finally:
        proc.kill()
        proc.wait(10)
    held = get(conn, job.id)
    assert held.state == "running" and held.attempts == 1  # the dead process still holds it on paper

    resumed: list[dict[str, object]] = []

    def finish(ctx: Context) -> None:
        resumed.append(ctx.checkpoint)
        with ctx.chunk({"done": 2}):
            ctx.conn.execute("INSERT INTO effect (job_id, what) VALUES (?, 'step1')", (ctx.job.id,))

    rt = Runtime(connect_fn=lambda: connect(path), handlers={"crash.demo": finish}, poll_seconds=0.05)
    rt.start()
    try:
        assert wait_for(lambda: get(conn, job.id).state == "succeeded")
    finally:
        rt.stop(5)
    assert resumed == [{"done": 1}]
    assert [w for _, w in conn.execute("SELECT job_id, what FROM effect ORDER BY rowid")] == ["step0", "step1"]
    assert get(conn, job.id).attempts == 2
    conn.close()
