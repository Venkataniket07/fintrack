"""services/jobs.py: handlers, the context they work through, outcomes, and the worker threads. All data is invented."""

import json
import sqlite3
import threading
import time
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest

from app.repo import jobs as repo
from app.repo.db import connect
from app.services import jobs as svc
from app.services.jobs import Context, ManualClock, PermanentError, RetryableError, Runtime


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    conn = connect(str(tmp_path / "rt.db"))
    conn.execute("CREATE TABLE effect (job_id INTEGER, what TEXT)")
    yield conn
    conn.close()


def runtime(handlers: dict[str, svc.Handler], clock: ManualClock | None = None, **kw: object) -> Runtime:
    return Runtime(handlers=handlers, clock=clock or ManualClock(), **kw)  # type: ignore[arg-type]


def add(db: sqlite3.Connection, rt: Runtime, job_type: str = "demo", payload: dict[str, object] | None = None, **kw: object) -> repo.Job:
    job, _ = svc.enqueue(db, job_type, payload, clock=rt.clock, **kw)  # type: ignore[arg-type]
    return job


def state(db: sqlite3.Connection, job_id: int) -> repo.Job:
    j = repo.get(db, job_id)
    assert j is not None
    return j


def effects(db: sqlite3.Connection) -> list[tuple[int, str]]:
    return db.execute("SELECT job_id, what FROM effect ORDER BY rowid").fetchall()


# outcomes


def test_a_handler_that_returns_succeeds_the_job_and_sees_its_payload(db: sqlite3.Connection) -> None:
    seen: list[object] = []
    rt = runtime({"demo": lambda ctx: seen.append((ctx.payload, ctx.attempt, ctx.checkpoint))})
    j = add(db, rt, payload={"import_id": 4})
    done = rt.run_one(db)
    assert done is not None and done.id == j.id and done.state == "succeeded"
    assert seen == [({"import_id": 4}, 1, {})]
    assert [e.event for e in repo.events(db, j.id)] == ["enqueued", "claimed", "succeeded"]


def test_nothing_is_run_when_nothing_is_due_or_no_handler_knows_the_kind(db: sqlite3.Connection) -> None:
    rt = runtime({"demo": lambda ctx: None})
    assert rt.run_one(db) is None
    other = add(db, rt, "other")
    later = add(db, rt, delay_seconds=30)
    assert rt.run_one(db) is None
    assert state(db, other.id).state == "queued" and state(db, later.id).state == "queued"
    rt.clock.advance(30)  # type: ignore[attr-defined]
    done = rt.run_one(db)
    assert done is not None and done.id == later.id


def test_a_permanent_error_is_dead_at_once_and_only_its_class_is_recorded(db: sqlite3.Connection) -> None:
    def handler(ctx: Context) -> None:
        raise PermanentError("the statement of Test Person for 12,345.67 is broken")

    rt = runtime({"demo": handler})
    j = add(db, rt)
    done = rt.run_one(db)
    assert done is not None and (done.state, done.last_error, done.attempts) == ("dead", "PermanentError", 1)
    assert "12,345" not in json.dumps(repo.events(db, j.id), default=str)


def test_any_other_error_is_retried_when_the_policy_gives_a_time_and_dead_otherwise(db: sqlite3.Connection) -> None:
    def boom(ctx: Context) -> None:
        raise RetryableError("busy")

    rt = runtime({"demo": boom}, retry_at=svc.no_retry)
    first = add(db, rt)
    done = rt.run_one(db)
    assert done is not None and done.state == "dead" and done.last_error == "RetryableError"  # the policy gave no time
    again = runtime({"demo": boom}, retry_at=lambda job, now: now + timedelta(seconds=10 * job.attempts))
    j = add(db, again)
    waiting = again.run_one(db)
    assert waiting is not None and waiting.id == j.id and waiting.state == "queued"
    assert waiting.run_after == repo.plus(repo.stamp(again.clock.now()), 10) and waiting.last_error == "RetryableError"
    assert again.run_one(db) is None  # not due yet
    again.clock.advance(10)  # type: ignore[attr-defined]
    assert again.run_one(db) is not None
    assert state(db, first.id).state == "dead"


def test_an_unexpected_error_does_not_stop_the_worker_or_leak_its_text(db: sqlite3.Connection) -> None:
    def handler(ctx: Context) -> None:
        raise ValueError("secret narration UPI-TEST")

    rt = runtime({"demo": handler})
    j = add(db, rt)
    done = rt.run_one(db)
    assert done is not None and done.last_error == "ValueError"
    assert "UPI-TEST" not in (state(db, j.id).last_error or "")
    ok = runtime({"demo": lambda ctx: None})
    add(db, ok)
    after = ok.run_one(db)
    assert after is not None and after.state == "succeeded"


# the context


def test_a_chunk_commits_its_effect_and_its_checkpoint_together_and_a_retry_resumes_after_it(db: sqlite3.Connection) -> None:
    calls: list[dict[str, object]] = []

    def handler(ctx: Context) -> None:
        calls.append(ctx.checkpoint)
        done = int(ctx.checkpoint.get("done", 0))  # type: ignore[call-overload]
        for step in range(done, 3):
            ctx.check()
            with ctx.chunk({"done": step + 1}):
                db_effect(ctx, f"step{step}")
            if step == 1 and ctx.attempt == 1:
                raise RetryableError("crash after step 1")

    def db_effect(ctx: Context, what: str) -> None:
        ctx.conn.execute("INSERT INTO effect (job_id, what) VALUES (?, ?)", (ctx.job.id, what))

    rt = runtime({"demo": handler}, retry_at=lambda job, now: now)
    j = add(db, rt)
    assert rt.run_one(db) is not None and state(db, j.id).state == "queued"
    done = rt.run_one(db)
    assert done is not None and done.state == "succeeded"
    assert calls == [{}, {"done": 2}]  # the second run began from the last committed chunk
    assert [w for _, w in effects(db)] == ["step0", "step1", "step2"]  # every step once


def test_a_chunk_that_fails_leaves_neither_effect_nor_checkpoint(db: sqlite3.Connection) -> None:
    def handler(ctx: Context) -> None:
        with ctx.chunk({"done": 1}):
            ctx.conn.execute("INSERT INTO effect (job_id, what) VALUES (?, 'half')", (ctx.job.id,))
            raise RuntimeError("fails inside the chunk")

    rt = runtime({"demo": handler})
    j = add(db, rt)
    rt.run_one(db)
    assert effects(db) == [] and state(db, j.id).checkpoint is None


def test_a_chunk_moves_the_lease_on(db: sqlite3.Connection) -> None:
    clock = ManualClock()
    held: list[str | None] = []

    def handler(ctx: Context) -> None:
        clock.advance(40)
        with ctx.chunk():
            pass
        held.append(repo.get(ctx.conn, ctx.job.id).lease_expires_at)  # type: ignore[union-attr]

    rt = runtime({"demo": handler}, clock, lease_seconds=60)
    add(db, rt)
    rt.run_one(db)
    assert held == [repo.plus(repo.stamp(clock.now()), 60)]


def test_a_worker_that_lost_its_lease_commits_nothing_and_leaves_the_job_to_its_new_holder(db: sqlite3.Connection, tmp_path: Path) -> None:
    clock = ManualClock()
    other = connect(str(tmp_path / "rt.db"))
    took: list[repo.Job] = []

    def slow(ctx: Context) -> None:
        clock.advance(120)  # the laptop slept; the lease (60 s) ended
        repo.reap(other, repo.stamp(clock.now()))
        got = repo.claim(other, "boot-b:w1", repo.stamp(clock.now()), repo.plus(repo.stamp(clock.now()), 60))
        assert got is not None
        took.append(got)
        with ctx.chunk({"done": 1}):  # the old worker wakes and tries to commit
            ctx.conn.execute("INSERT INTO effect (job_id, what) VALUES (?, 'zombie')", (ctx.job.id,))

    try:
        rt = runtime({"demo": slow}, clock, lease_seconds=60)
        j = add(db, rt)
        rt.run_one(db)
        assert effects(db) == []
        mine = state(db, j.id)
        assert mine.state == "running" and mine.lease_owner == "boot-b:w1" and mine.lease_token == took[0].lease_token
    finally:
        other.close()


def test_a_cancel_is_noticed_between_chunks_and_keeps_what_was_committed(db: sqlite3.Connection) -> None:
    clock = ManualClock()

    def handler(ctx: Context) -> None:
        with ctx.chunk({"done": 1}):
            ctx.conn.execute("INSERT INTO effect (job_id, what) VALUES (?, 'one')", (ctx.job.id,))
        repo.cancel(ctx.conn, ctx.job.id, repo.stamp(clock.now()))  # someone asks it to stop
        ctx.check()
        with ctx.chunk({"done": 2}):  # not reached
            ctx.conn.execute("INSERT INTO effect (job_id, what) VALUES (?, 'two')", (ctx.job.id,))

    rt = runtime({"demo": handler}, clock)
    j = add(db, rt)
    done = rt.run_one(db)
    assert done is not None and done.state == "cancelled" and done.cancel_requested is False
    assert [w for _, w in effects(db)] == ["one"] and json.loads(done.checkpoint or "") == {"done": 1}
    assert j.id == done.id


def test_a_handler_that_ignores_a_cancel_finishes_as_succeeded(db: sqlite3.Connection) -> None:
    clock = ManualClock()

    def handler(ctx: Context) -> None:
        repo.cancel(ctx.conn, ctx.job.id, repo.stamp(clock.now()))

    rt = runtime({"demo": handler}, clock)
    add(db, rt)
    done = rt.run_one(db)
    assert done is not None and done.state == "succeeded"


def test_a_shutdown_is_noticed_between_chunks_and_the_job_is_handed_back_with_its_attempt_refunded(db: sqlite3.Connection) -> None:
    def handler(ctx: Context) -> None:
        with ctx.chunk({"done": 1}):
            pass
        ctx.check()
        raise AssertionError("a closing app must not start another chunk")

    rt = runtime({"demo": handler})
    j = add(db, rt)
    rt.stopping.set()
    done = rt.run_one(db)
    assert done is not None and done.id == j.id and (done.state, done.attempts) == ("queued", 0)
    assert json.loads(done.checkpoint or "") == {"done": 1}  # and it will resume from there


# the threads


def wait_for(cond, timeout: float = 15.0) -> bool:  # type: ignore[no-untyped-def]
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_no_thread_is_made_when_no_handler_is_registered(tmp_path: Path) -> None:
    before = threading.active_count()
    assert svc.start(handlers={}) is None
    assert threading.active_count() == before


def test_workers_pick_up_a_job_when_it_is_added_and_stop_when_asked(tmp_path: Path) -> None:
    path = str(tmp_path / "threads.db")
    conn = connect(path)
    ran: list[int] = []
    rt = Runtime(connect_fn=lambda: connect(path), handlers={"demo": lambda ctx: ran.append(ctx.job.id)}, poll_seconds=30)
    rt.start()
    try:
        time.sleep(0.2)  # the worker is waiting, with a long poll: only a wake-up can reach it quickly
        svc._runtime = rt
        job, _ = svc.enqueue(conn, "demo", {"n": 1})
        assert wait_for(lambda: ran == [job.id])
    finally:
        svc._runtime = None
        assert rt.stop(5) == []
        conn.close()
    assert not [t for t in threading.enumerate() if t.name.startswith("jobs-w")]


def test_a_shutdown_hands_a_running_job_back_to_the_queue(tmp_path: Path) -> None:
    path = str(tmp_path / "stop.db")
    conn = connect(path)
    started = threading.Event()

    def handler(ctx: Context) -> None:
        started.set()
        while True:  # a long job that works in small chunks
            ctx.check()
            time.sleep(0.01)

    rt = Runtime(connect_fn=lambda: connect(path), handlers={"demo": handler}, poll_seconds=0.05)
    rt.start()
    j, _ = svc.enqueue(conn, "demo", clock=rt.clock)
    assert started.wait(15)
    assert rt.stop(10) == []
    back = state(conn, j.id)
    conn.close()
    assert (back.state, back.attempts, back.lease_owner) == ("queued", 0, None)


def test_several_workers_run_every_job_once(tmp_path: Path) -> None:
    path = str(tmp_path / "many.db")
    conn = connect(path)
    seen: list[int] = []
    guard = threading.Lock()

    def handler(ctx: Context) -> None:
        with guard:
            seen.append(ctx.job.id)

    rt = Runtime(connect_fn=lambda: connect(path), handlers={"demo": handler}, workers=3, poll_seconds=0.05)
    ids = [svc.enqueue(conn, "demo", {"n": n}, clock=rt.clock)[0].id for n in range(25)]
    rt.start()
    try:
        assert wait_for(lambda: len(seen) == 25)
    finally:
        assert rt.stop(10) == []
    assert sorted(seen) == ids
    assert repo.count_by_state(conn) == {"succeeded": 25}
    conn.close()


def test_a_key_adds_one_job_through_the_service(db: sqlite3.Connection) -> None:
    rt = runtime({"demo": lambda ctx: None})
    a, made = svc.enqueue(db, "demo", key="import.after:1", clock=rt.clock)
    b, again = svc.enqueue(db, "demo", key="import.after:1", clock=rt.clock)
    assert made and not again and a.id == b.id


def test_the_registry_names_a_handler_for_a_kind(db: sqlite3.Connection) -> None:
    @svc.register("test.registered")
    def handler(ctx: Context) -> None:
        return None

    try:
        assert svc.HANDLERS["test.registered"] is handler
    finally:
        svc.HANDLERS.pop("test.registered")
