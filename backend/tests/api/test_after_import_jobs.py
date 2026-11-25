"""The steps after an import as a job in the queue (the `jobs_after_import` flag set to `jobs`). Jobs are run by hand with
a Runtime, so no thread is needed. Invented data."""

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import config
from app.repo import accounts, parties
from app.repo import imports as imports_repo
from app.repo import jobs as jobs_repo
from app.services import after_import, imports, jobs_mode, preview
from app.services import jobs as svc
from app.services.imports import CommitRequest
from app.services.jobs import ManualClock, Runtime
from tests.api.test_imports_api import upload


@pytest.fixture(autouse=True)
def jobs_flag(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    preview.forget_all()
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr(config, "JOBS_AFTER_IMPORT", "jobs")
    monkeypatch.setattr(after_import, "INLINE", False)
    yield
    assert after_import.wait_idle(30)


def account(db: sqlite3.Connection, number: str = "XXXXXXXXXX0001", bank: str = "HDFC") -> int:
    return accounts.create_account(db, parties.get_self_party(db).id, "savings", f"Test {bank}", bank, number).id


def commit(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes], name: str = "hdfc_statement.xlsx",
           acc: int | None = None) -> Any:
    token = upload(client, fx, name).json()["token"]
    r = client.post("/api/imports/commit", json={"token": token, "account_id": acc or account(db)})
    assert r.status_code == 200, r.text
    return r.json()


def steps(client: TestClient, import_id: int) -> Any:
    return client.get(f"/api/imports/{import_id}/steps").json()


def finished(db: sqlite3.Connection, import_id: int) -> bool:
    return db.execute('SELECT hooks_done_at FROM "import" WHERE id = ?', (import_id,)).fetchone()[0] is not None


def fresh() -> ManualClock:
    """A clock just ahead of the real time, which is when the commit added its job."""
    return ManualClock(datetime.now(UTC) + timedelta(minutes=1))


def runtime(clock: ManualClock | None = None) -> Runtime:
    return Runtime(handlers={after_import.JOB_TYPE: svc.HANDLERS[after_import.JOB_TYPE]}, clock=clock or fresh())


class Hooks:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, results: list[object]) -> None:
        """One step per item: True or False is what it returns, an exception is raised once."""
        self.calls: list[int] = []
        self.results = results
        steps_ = [self.make(n) for n in range(len(results))]
        monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", steps_)

    def make(self, n: int):  # type: ignore[no-untyped-def]
        def hook(conn: sqlite3.Connection, import_id: int) -> bool:
            self.calls.append(n)
            r = self.results[n]
            if isinstance(r, Exception):
                self.results[n] = True  # it fails once
                raise r
            return bool(r)
        hook.__qualname__ = f"step{n}"
        return hook


def only_job(db: sqlite3.Connection) -> jobs_repo.Job:
    (j,) = jobs_repo.list_jobs(db, limit=10)
    return j


# the flag


def test_the_flag_is_thread_until_it_is_set_and_the_environment_wins(db: sqlite3.Connection,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "JOBS_AFTER_IMPORT", None)
    assert jobs_mode.mode(db) == "thread"
    jobs_mode.set_mode(db, "jobs")
    assert jobs_mode.mode(db) == "jobs"
    monkeypatch.setattr(config, "JOBS_AFTER_IMPORT", "thread")
    assert jobs_mode.mode(db) == "thread"
    monkeypatch.setattr(config, "JOBS_AFTER_IMPORT", None)
    db.execute("UPDATE app_setting SET value = 9 WHERE key = 'jobs_after_import'")
    assert jobs_mode.mode(db) == "thread"  # a number this version does not know
    with pytest.raises(ValueError):
        jobs_mode.set_mode(db, "both")


def test_with_the_thread_flag_a_commit_adds_no_job(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes],
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "JOBS_AFTER_IMPORT", "thread")
    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [lambda conn, import_id: True])
    body = commit(client, db, fx)
    assert after_import.wait_idle(30)
    assert jobs_repo.list_jobs(db) == [] and steps(client, body["import_id"]) == {"status": "done"}


# a commit adds a job; running it finishes the import


def test_a_commit_answers_at_once_and_leaves_one_job_for_the_steps(client: TestClient, db: sqlite3.Connection,
                                                                   fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    hooks = Hooks(monkeypatch, [True, True])
    body = commit(client, db, fx)
    assert body["steps"] == "running" and hooks.calls == []
    j = only_job(db)
    assert (j.job_type, j.state, j.idempotency_key, j.payload) == (
        "import.after", "queued", f"import.after:{body['import_id']}", f'{{"import_id": {body["import_id"]}}}')
    assert steps(client, body["import_id"]) == {"status": "running"} and not finished(db, body["import_id"])

    done = runtime().run_one(db)
    assert done is not None and done.state == "succeeded" and hooks.calls == [0, 1]
    assert finished(db, body["import_id"]) and steps(client, body["import_id"]) == {"status": "done"}


def test_a_step_that_failed_is_tried_again_alone_after_a_wait_and_the_job_ends_dead_if_it_never_finishes(
        client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    hooks = Hooks(monkeypatch, [True, False, True])
    n = commit(client, db, fx)["import_id"]
    clock = fresh()
    rt = runtime(clock)

    first = rt.run_one(db)
    assert first is not None and first.state == "queued" and first.last_error == "RetryableError"
    assert hooks.calls == [0, 1, 2]  # the step after the failed one still ran
    assert first.checkpoint is not None and '"0:step0"' in first.checkpoint and '"1:step1"' not in first.checkpoint
    assert steps(client, n) == {"status": "running"}  # waiting to be tried again counts as running
    assert not finished(db, n)
    assert rt.run_one(db) is None  # not due yet
    clock.advance(400)
    rt.run_one(db)
    assert hooks.calls == [0, 1, 2, 1]  # only the step that had not finished
    clock.advance(400)
    last = rt.run_one(db)
    assert last is not None and last.state == "dead" and hooks.calls == [0, 1, 2, 1, 1]
    assert steps(client, n) == {"status": "failed"}
    assert imports_repo.awaiting_hooks(db) == [n]  # left for the next start


def test_a_crash_after_a_step_resumes_after_it(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes],
                                               monkeypatch: pytest.MonkeyPatch) -> None:
    hooks = Hooks(monkeypatch, [True, RuntimeError("test failure"), True])
    n = commit(client, db, fx)["import_id"]
    clock = fresh()
    rt = runtime(clock)
    first = rt.run_one(db)
    assert first is not None and first.state == "queued" and first.last_error == "RuntimeError"
    assert hooks.calls == [0, 1]  # the step that raised stopped the run; the one before it is kept
    clock.advance(400)
    second = rt.run_one(db)
    assert second is not None and second.state == "succeeded" and hooks.calls == [0, 1, 1, 2]
    assert finished(db, n)


def test_running_the_job_again_after_it_finished_does_nothing(client: TestClient, db: sqlite3.Connection,
                                                               fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    hooks = Hooks(monkeypatch, [True, True])
    n = commit(client, db, fx)["import_id"]
    first = only_job(db)
    rt = runtime()
    rt.run_one(db)
    assert jobs_repo.retry(db, first.id, jobs_repo.stamp(rt.clock.now())) is None  # a finished job is not retried
    again, created = svc.enqueue(db, "import.after", {"import_id": n}, key=after_import.job_key(n), clock=rt.clock)
    assert created
    done = rt.run_one(db)
    assert done is not None and done.id == again.id and done.state == "succeeded"
    assert hooks.calls == [0, 1]  # the second delivery found nothing left to do


def test_an_import_undone_before_its_job_runs_is_left_alone(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes],
                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    hooks = Hooks(monkeypatch, [True])
    n = commit(client, db, fx)["import_id"]
    db.execute("UPDATE \"import\" SET status = 'undone', undone_at = created_at")
    done = runtime().run_one(db)
    assert done is not None and done.state == "succeeded" and hooks.calls == []
    assert steps(client, n) == {"status": "done"}


def test_a_job_that_lost_its_lease_changes_nothing(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes],
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    n = commit(client, db, fx)["import_id"]
    seen: list[int] = []

    def hook(conn: sqlite3.Connection, import_id: int) -> bool:
        seen.append(import_id)
        conn.execute("UPDATE job SET lease_token = lease_token + 1")  # another worker took the job over, mid-step
        return True

    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [hook])
    rt = runtime()
    rt.run_one(db)
    assert seen == [n] and not finished(db, n)
    assert only_job(db).checkpoint is None


# startup and flipping the flag


def test_at_startup_an_unfinished_import_gets_one_job_and_the_startup_does_not_wait(
        db: sqlite3.Connection, fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.api.test_preview_service import make_account, run
    hooks = Hooks(monkeypatch, [False])  # the steps did not finish when the app stopped
    n = imports.commit(db, CommitRequest(run(db, fx, "hdfc_statement.xlsx").token, make_account(db))).import_id
    hooks.results[0], hooks.calls = True, []
    assert imports_repo.awaiting_hooks(db) == [n]
    assert after_import.resume_pending(db) == 1
    assert after_import.resume_pending(db) == 1  # the next start finds the job still waiting: still one
    assert only_job(db).idempotency_key == after_import.job_key(n) and hooks.calls == []
    runtime().run_one(db)
    assert finished(db, n) and after_import.resume_pending(db) == 0


def test_a_job_left_behind_when_the_flag_goes_back_to_thread_still_runs(client: TestClient, db: sqlite3.Connection,
                                                                         fx: dict[str, bytes],
                                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    hooks = Hooks(monkeypatch, [True])
    n = commit(client, db, fx)["import_id"]
    monkeypatch.setattr(config, "JOBS_AFTER_IMPORT", "thread")
    assert steps(client, n) == {"status": "running"}  # its job is still waiting
    runtime().run_one(db)
    assert hooks.calls == [0] and finished(db, n)


def test_the_test_switch_still_runs_the_steps_in_the_request_whatever_the_flag(client: TestClient, db: sqlite3.Connection,
                                                                                fx: dict[str, bytes],
                                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    hooks = Hooks(monkeypatch, [True])
    monkeypatch.setattr(after_import, "INLINE", True)
    n = commit(client, db, fx)["import_id"]
    assert hooks.calls == [0] and finished(db, n) and jobs_repo.list_jobs(db) == []


def test_the_retry_wait_is_the_backoff_not_a_fixed_one(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes],
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    Hooks(monkeypatch, [False])
    commit(client, db, fx)
    clock = fresh()
    j = runtime(clock).run_one(db)
    assert j is not None
    wait = datetime.fromisoformat(j.run_after) - clock.now()
    assert timedelta(seconds=2.5) <= wait <= timedelta(seconds=5)


# the steps after an undo


def undo_runtime(clock: ManualClock | None = None) -> Runtime:
    return Runtime(handlers={after_import.UNDO_JOB_TYPE: svc.HANDLERS[after_import.UNDO_JOB_TYPE]}, clock=clock or fresh())


class UndoHooks:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, results: list[object]) -> None:
        """Like Hooks, for the steps after an undo."""
        self.calls: list[tuple[int, int]] = []
        self.results = results
        monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [])
        monkeypatch.setattr(imports, "POST_UNDO_HOOKS", [self.make(n) for n in range(len(results))])

    def make(self, n: int):  # type: ignore[no-untyped-def]
        def hook(conn: sqlite3.Connection, import_id: int) -> bool:
            self.calls.append((n, import_id))
            r = self.results[n]
            if isinstance(r, Exception):
                self.results[n] = True
                raise r
            return bool(r)
        hook.__qualname__ = f"undo_step{n}"
        return hook


def undone(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes]) -> int:
    n = commit(client, db, fx)["import_id"]
    runtime().run_one(db)  # its own steps
    r = client.post(f"/api/imports/{n}/undo")
    assert r.status_code == 200, r.text
    return n


def test_with_the_jobs_flag_an_undo_answers_first_and_a_job_runs_the_steps_after_it(
        client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    hooks = UndoHooks(monkeypatch, [True, True])
    n = undone(client, db, fx)
    assert hooks.calls == []
    j = jobs_repo.list_jobs(db, "queued")[0]
    assert (j.job_type, j.idempotency_key, j.payload) == ("import.undo_hooks", f"import.undo_hooks:{n}", f'{{"import_id": {n}}}')
    done = undo_runtime().run_one(db)
    assert done is not None and done.state == "succeeded" and hooks.calls == [(0, n), (1, n)]


def test_with_the_thread_flag_the_steps_after_an_undo_run_in_the_request(
        client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "JOBS_AFTER_IMPORT", "thread")
    hooks = UndoHooks(monkeypatch, [True])
    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [lambda conn, import_id: True])
    n = commit(client, db, fx)["import_id"]
    assert after_import.wait_idle(30)
    client.post(f"/api/imports/{n}/undo")
    assert hooks.calls == [(0, n)] and jobs_repo.list_jobs(db) == []


def test_a_step_after_an_undo_that_failed_is_tried_again_alone_after_a_wait(
        client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    hooks = UndoHooks(monkeypatch, [True, RuntimeError("test failure"), True])
    n = undone(client, db, fx)
    clock = fresh()
    rt = undo_runtime(clock)
    first = rt.run_one(db)
    assert first is not None and first.state == "queued" and first.last_error == "RuntimeError"
    assert hooks.calls == [(0, n), (1, n)]
    clock.advance(400)
    second = rt.run_one(db)
    assert second is not None and second.state == "succeeded" and hooks.calls == [(0, n), (1, n), (1, n), (2, n)]


def test_an_undo_twice_over_adds_one_job_while_the_first_waits(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes],
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    UndoHooks(monkeypatch, [True])
    n = undone(client, db, fx)
    again, created = svc.enqueue(db, after_import.UNDO_JOB_TYPE, {"import_id": n}, key=f"{after_import.UNDO_JOB_TYPE}:{n}")
    assert not created and again.job_type == "import.undo_hooks"


def test_the_test_switch_runs_the_steps_after_an_undo_in_the_request_whatever_the_flag(
        client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    hooks = UndoHooks(monkeypatch, [True])
    n = commit(client, db, fx)["import_id"]
    runtime().run_one(db)
    monkeypatch.setattr(after_import, "INLINE", True)
    client.post(f"/api/imports/{n}/undo")
    assert hooks.calls == [(0, n)]
