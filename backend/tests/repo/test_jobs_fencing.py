"""The queue under two workers: a claim is never given twice, and a worker that lost its lease can change nothing.
Real connections and threads on a file database. All data is invented."""

import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.repo import jobs
from app.repo.db import connect, transaction
from app.repo.jobs import LeaseLost

T0 = datetime(2026, 11, 24, 10, 0, 0, tzinfo=UTC)


def at(seconds: float = 0) -> str:
    return jobs.plus(jobs.stamp(T0), seconds)


@pytest.fixture
def path(tmp_path: Path) -> str:
    p = str(tmp_path / "queue.db")
    conn = connect(p)
    conn.execute("CREATE TABLE effect (job_id INTEGER, who TEXT)")  # what a handler writes
    conn.close()
    return p


# a worker that lost its lease


def work(conn: sqlite3.Connection, job: jobs.Job, who: str, now: float) -> None:
    """One chunk of a handler: the lease check first, then its effect, in one transaction."""
    with transaction(conn):
        jobs.check_lease(conn, job.id, job.lease_token, at(now))
        conn.execute("INSERT INTO effect (job_id, who) VALUES (?, ?)", (job.id, who))


def effects(conn: sqlite3.Connection) -> list[tuple[int, str]]:
    return conn.execute("SELECT job_id, who FROM effect ORDER BY rowid").fetchall()


def test_a_worker_that_slept_past_its_lease_cannot_commit_after_another_took_over(path: str) -> None:
    a, b = connect(path), connect(path)
    try:
        jobs.enqueue(a, "demo", now=at(0))
        first = jobs.claim(a, "boot:a", at(0), at(60))
        assert first is not None
        work(a, first, "a", 1)  # while it holds the lease, its chunk commits
        # the laptop sleeps; the lease ends and the reaper gives the job to someone else
        assert jobs.reap(b, at(120)) == [(first.id, "queued")]
        second = jobs.claim(b, "boot:b", at(121), at(181))
        assert second is not None and second.id == first.id and second.lease_token == first.lease_token + 1
        with pytest.raises(LeaseLost):
            work(a, first, "a", 130)  # the old worker wakes up
        with pytest.raises(LeaseLost):
            jobs.succeed(a, first.id, first.lease_token, at(131))
        with pytest.raises(LeaseLost):
            jobs.save_checkpoint(a, first.id, first.lease_token, {"step": 9}, at(131))
        work(b, second, "b", 140)
        jobs.succeed(b, second.id, second.lease_token, at(141))
        assert effects(a) == [(first.id, "a"), (first.id, "b")]  # nothing the zombie tried is there
        done = jobs.get(a, first.id)
        assert done is not None and done.state == "succeeded" and done.checkpoint is None
    finally:
        a.close()
        b.close()


def test_an_effect_written_before_the_failed_check_is_rolled_back_with_it(path: str) -> None:
    conn = connect(path)
    try:
        jobs.enqueue(conn, "demo", now=at(0))
        old = jobs.claim(conn, "boot:a", at(0), at(60))
        assert old is not None
        jobs.reap(conn, at(61))
        jobs.claim(conn, "boot:b", at(62), at(122))
        with pytest.raises(LeaseLost):
            with transaction(conn):
                conn.execute("INSERT INTO effect (job_id, who) VALUES (?, 'zombie')", (old.id,))
                jobs.check_lease(conn, old.id, old.lease_token, at(70))
        assert effects(conn) == []
    finally:
        conn.close()


def test_a_chunk_and_its_checkpoint_stand_or_fall_together(path: str) -> None:
    conn = connect(path)
    try:
        jobs.enqueue(conn, "demo", now=at(0))
        job = jobs.claim(conn, "boot:a", at(0), at(60))
        assert job is not None
        with pytest.raises(RuntimeError):
            with transaction(conn):
                conn.execute("INSERT INTO effect (job_id, who) VALUES (?, 'a')", (job.id,))
                jobs.save_checkpoint(conn, job.id, job.lease_token, {"done": 1}, at(1))
                raise RuntimeError("the chunk failed after the checkpoint was written")
        assert effects(conn) == []
        held = jobs.get(conn, job.id)
        assert held is not None and held.checkpoint is None
        with transaction(conn):
            conn.execute("INSERT INTO effect (job_id, who) VALUES (?, 'a')", (job.id,))
            jobs.save_checkpoint(conn, job.id, job.lease_token, {"done": 1}, at(2))
        held = jobs.get(conn, job.id)
        assert held is not None and held.checkpoint == '{"done": 1}' and len(effects(conn)) == 1
    finally:
        conn.close()


def test_the_lease_is_fenced_by_the_token_not_by_the_clock(path: str) -> None:
    """A worker whose lease ran out on the clock, with nobody having taken the job, still holds it; a clock that jumps
    cannot make a worker lose or win a job that it does not hold."""
    conn = connect(path)
    try:
        jobs.enqueue(conn, "demo", now=at(0))
        job = jobs.claim(conn, "boot:a", at(0), at(60))
        assert job is not None
        work(conn, job, "a", 10_000)  # far past its lease, not taken over
        jobs.heartbeat(conn, job.id, job.lease_token, at(10_001), at(10_061))
        jobs.succeed(conn, job.id, job.lease_token, at(10_002))
        # and a clock set back cannot revive a finished job
        with pytest.raises(LeaseLost):
            work(conn, job, "a", -500)
    finally:
        conn.close()


# a claim is never given twice


def race(path: str, jobs_made: int, threads: int) -> list[int]:
    seed = connect(path)
    for i in range(jobs_made):
        jobs.enqueue(seed, "demo", {"i": i}, now=at(0))
    seed.close()
    got: list[int] = []
    guard = threading.Lock()
    start = threading.Barrier(threads)
    errors: list[BaseException] = []

    def worker(n: int) -> None:
        conn = connect(path)
        try:
            start.wait()
            while True:
                job = jobs.claim(conn, f"boot:w{n}", at(1), at(61))
                if job is None:
                    return
                with guard:
                    got.append(job.id)
        except BaseException as e:  # a worker that crashes must fail the test, not hide
            errors.append(e)
        finally:
            conn.close()

    ts = [threading.Thread(target=worker, args=(n,)) for n in range(threads)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(60)
    assert not errors, errors
    return got


@pytest.mark.parametrize("round_", range(12))
def test_no_job_is_claimed_twice_and_none_is_missed(tmp_path: Path, round_: int) -> None:
    got = race(str(tmp_path / f"race{round_}.db"), jobs_made=30, threads=5)
    assert sorted(got) == sorted(set(got)) and len(got) == 30


def test_the_same_key_enqueued_from_many_threads_makes_one_job(tmp_path: Path) -> None:
    path = str(tmp_path / "keys.db")
    connect(path).close()
    made: list[bool] = []
    guard = threading.Lock()
    start = threading.Barrier(6)

    def add() -> None:
        conn = connect(path)
        try:
            start.wait()
            _, created = jobs.enqueue(conn, "demo", now=at(0), idempotency_key="import.after:1")
            with guard:
                made.append(created)
        finally:
            conn.close()

    ts = [threading.Thread(target=add) for _ in range(6)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(60)
    assert sorted(made) == [False] * 5 + [True]
    check = connect(path)
    try:
        assert check.execute("SELECT count(*) FROM job").fetchone()[0] == 1
    finally:
        check.close()
