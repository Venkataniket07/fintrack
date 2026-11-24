"""Random sequences of every action on the queue never reach a state the design forbids. All data is invented."""

import shutil
import sqlite3
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import pytest
from hypothesis import HealthCheck, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule

from app.repo import jobs
from app.repo.db import connect
from app.repo.jobs import FINAL, KeyInUse, LeaseLost

T0 = datetime(2026, 11, 24, 10, 0, 0, tzinfo=UTC)
KEYS = [None, "a", "b"]

_template = Path(tempfile.mkdtemp()) / "template.db"
connect(str(_template)).close()


class Queue(RuleBasedStateMachine):
    """The queue, driven by whatever a worker, the reaper, startup and a person might do, in any order."""

    def __init__(self) -> None:
        super().__init__()
        self.dir = Path(tempfile.mkdtemp())
        self.path = self.dir / "q.db"
        shutil.copy(_template, self.path)
        self.db: sqlite3.Connection = connect(str(self.path))
        self.clock = 0.0
        self.held: list[tuple[int, int]] = []  # (job id, token) of every claim made, including ones that ended
        self.tokens: dict[int, int] = {}

    def teardown(self) -> None:
        self.db.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def now(self) -> str:
        return jobs.plus(jobs.stamp(T0), self.clock)

    def job(self, job_id: int) -> jobs.Job:
        j = jobs.get(self.db, job_id)
        assert j is not None
        return j

    @rule(key=st.sampled_from(KEYS), attempts=st.integers(1, 3), priority=st.integers(0, 2), delay=st.integers(0, 30))
    def enqueue(self, key: str | None, attempts: int, priority: int, delay: int) -> None:
        job, created = jobs.enqueue(self.db, "demo", now=self.now(), max_attempts=attempts, priority=priority, idempotency_key=key,
                                    run_after=jobs.plus(self.now(), delay))
        assert (job.state in ("queued", "running")) or created

    @rule()
    def claim(self) -> None:
        got = jobs.claim(self.db, f"boot:{len(self.held)}", self.now(), jobs.plus(self.now(), 30))
        if got is not None:
            assert got.state == "running" and got.attempts >= 1 and got.attempts <= got.max_attempts
            self.held.append((got.id, got.lease_token))

    def pick(self, data: st.DataObject) -> tuple[int, int]:
        return data.draw(st.sampled_from(self.held))

    @precondition(lambda self: self.held)
    @rule(data=st.data(), action=st.sampled_from(["succeed", "fail", "fail_final", "release", "ack", "check", "beat", "save"]))
    def worker_acts(self, data: st.DataObject, action: str) -> None:
        job_id, token = self.pick(data)
        before = self.job(job_id)
        holds = before.state == "running" and before.lease_token == token
        now = self.now()
        calls = {
            "succeed": lambda: jobs.succeed(self.db, job_id, token, now),
            "fail": lambda: jobs.fail(self.db, job_id, token, now, "boom", retry_at=jobs.plus(now, 5)),
            "fail_final": lambda: jobs.fail(self.db, job_id, token, now, "bad", retry_at=None),
            "release": lambda: jobs.release(self.db, job_id, token, now),
            "ack": lambda: jobs.acknowledge_cancel(self.db, job_id, token, now),
            "check": lambda: jobs.check_lease(self.db, job_id, token, now),
            "beat": lambda: jobs.heartbeat(self.db, job_id, token, now, jobs.plus(now, 30)),
            "save": lambda: jobs.save_checkpoint(self.db, job_id, token, {"at": self.clock}, now),
        }
        if holds:
            calls[action]()
        else:  # a worker that does not hold the lease can change nothing
            with pytest.raises(LeaseLost):
                calls[action]()
            assert self.job(job_id) == before

    @rule(data=st.data())
    @precondition(lambda self: self.held)
    def cancel(self, data: st.DataObject) -> None:
        jobs.cancel(self.db, self.pick(data)[0], self.now())

    @rule(data=st.data())
    @precondition(lambda self: self.held)
    def retry(self, data: st.DataObject) -> None:
        job_id = self.pick(data)[0]
        before = self.job(job_id)
        try:
            out = jobs.retry(self.db, job_id, self.now())
        except KeyInUse:
            assert self.job(job_id) == before
            return
        assert (out is not None) == (before.state in ("dead", "cancelled"))

    @rule(seconds=st.integers(0, 120))
    def time_passes(self, seconds: int) -> None:
        self.clock += seconds

    @rule()
    def reap(self) -> None:
        for job_id, state in jobs.reap(self.db, self.now()):
            assert self.job(job_id).state == state and state in ("queued", "dead", "cancelled")

    @rule()
    def start_again(self) -> None:
        running = {j.id for j in jobs.list_jobs(self.db, "running")}
        out = jobs.recover(self.db, self.now(), "boot:new:")
        assert {i for i, _ in out} == running  # every running job belonged to an earlier start

    @invariant()
    def the_data_is_always_consistent(self) -> None:
        for j in jobs.list_jobs(self.db, limit=1000):
            assert j.state in jobs.STATES
            assert 0 <= j.attempts <= j.max_attempts
            assert (j.state == "running") == (j.lease_owner is not None)
            assert (j.state in FINAL) == (j.finished_at is not None)
            assert j.lease_token >= self.tokens.get(j.id, 0)  # a token only ever goes up
            self.tokens[j.id] = j.lease_token
            trail = jobs.events(self.db, j.id)
            assert trail and trail[0].event == "enqueued" and trail[0].to_state == "queued"
            assert trail[-1].to_state == j.state or (trail[-1].event == "cancel_requested" and j.state == "running")
            state = None
            for e in trail:
                if e.event not in ("enqueued", "cancel_requested"):
                    assert e.from_state == state, (e, state)  # no change of state goes unrecorded or out of order
                if e.from_state in FINAL:
                    assert e.event == "retried"  # a finished job leaves its state only by a manual retry
                state = e.to_state
        keys = [j.idempotency_key for j in jobs.list_jobs(self.db, limit=1000)
                if j.idempotency_key and j.state in ("queued", "running")]
        assert len(keys) == len(set(keys))


Queue.TestCase.settings = settings(max_examples=40, stateful_step_count=30, deadline=None,
                                   suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large, HealthCheck.filter_too_much])
TestQueue = Queue.TestCase
