"""The job workers start with the app and stop with it. All data is invented."""

import sqlite3
import threading
import time

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.repo import jobs as repo
from app.repo import schedules as sched
from app.services import jobs as svc
from app.services.jobs import Context
from tests.api.conftest import BASE


def wait_for(cond, timeout: float = 15.0) -> bool:  # type: ignore[no-untyped-def]
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def worker_threads() -> list[str]:
    return [t.name for t in threading.enumerate() if t.name.startswith("jobs-w")]


def test_the_app_makes_no_job_thread_when_no_handler_is_registered(db: sqlite3.Connection,
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(svc, "HANDLERS", {})
    with TestClient(app, base_url=BASE) as c:
        assert c.get("/api/health").json()["status"] == "ok"
        assert worker_threads() == []
    assert sched.list_schedules(db) == []


def test_the_app_keeps_its_housekeeping_schedule_and_the_workers_stop_with_it(db: sqlite3.Connection) -> None:
    with TestClient(app, base_url=BASE) as c:
        assert c.get("/api/health").json()["status"] == "ok"
        assert worker_threads() != []
        found = sched.get_by_name(db, "jobs.prune")
        assert found is not None and (found.kind, found.daily_at, found.enabled) == ("daily_at", "03:30", True)
    assert worker_threads() == []


def test_a_job_waiting_when_the_app_starts_is_run_and_the_workers_stop_with_the_app(db: sqlite3.Connection,
                                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[int] = []
    monkeypatch.setitem(svc.HANDLERS, "test.lifecycle", lambda ctx: ran.append(ctx.job.id))
    job, _ = svc.enqueue(db, "test.lifecycle", {"n": 1})
    with TestClient(app, base_url=BASE) as c:
        assert c.get("/api/health").json()["status"] == "ok"
        assert wait_for(lambda: ran == [job.id])
        assert worker_threads() != []
    assert worker_threads() == []
    done = repo.get(db, job.id)
    assert done is not None and done.state == "succeeded"


def test_a_job_running_when_the_app_closes_is_handed_back_and_runs_again_at_the_next_start(
        db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    started = threading.Event()
    first = {"run": True}
    finished: list[int] = []

    def handler(ctx: Context) -> None:
        if first["run"]:
            first["run"] = False
            started.set()
            while True:  # works in small chunks until the app closes
                ctx.check()
                time.sleep(0.01)
        finished.append(ctx.job.id)

    monkeypatch.setitem(svc.HANDLERS, "test.lifecycle", handler)
    job, _ = svc.enqueue(db, "test.lifecycle")
    with TestClient(app, base_url=BASE):
        assert started.wait(15)
    held = repo.get(db, job.id)
    assert held is not None and (held.state, held.attempts) == ("queued", 0)  # handed back, the attempt not counted
    with TestClient(app, base_url=BASE):
        assert wait_for(lambda: finished == [job.id])
    done = repo.get(db, job.id)
    assert done is not None and done.state == "succeeded"
