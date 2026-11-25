"""Applying, undoing and resuming a ruleset as a job (the `jobs_rules_apply` flag set to `jobs`). Jobs are run by hand with a
Runtime. The oracle is the same as for the in-request apply: what a plain re-run of the rules leaves on the same ledger.
All data is invented."""

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app import config
from app.repo import jobs as jobs_repo
from app.repo import rules as repo
from app.repo import settings
from app.services import jobs as svc_jobs
from app.services import rules as svc
from app.services import rules_apply as ap
from app.services.jobs import ManualClock, Runtime
from tests.repo.rules_support import B, ledger, rs, table
from tests.repo.test_rules_apply import REAL_RECORD, expected_after


@pytest.fixture(autouse=True)
def oracle_dir(tmp_path: Path) -> None:
    (tmp_path / "oracle").mkdir()


@pytest.fixture(autouse=True)
def jobs_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "JOBS_RULES_APPLY", "jobs")


def draft_of(db: sqlite3.Connection) -> int:
    d = svc.new_draft(db)
    return svc.edit_draft(db, d.id, rs(B), expected_revision=d.revision).id


def runtime() -> Runtime:
    """A clock just ahead of the real time, which is when a job is added."""
    return Runtime(handlers={ap.JOB_TYPE: svc_jobs.HANDLERS[ap.JOB_TYPE]}, clock=ManualClock(datetime.now(UTC) + timedelta(minutes=1)))


def only_job(db: sqlite3.Connection) -> jobs_repo.Job:
    (j,) = jobs_repo.list_jobs(db, limit=10)
    return j


def run_of(db: sqlite3.Connection, run_id: int) -> repo.Run:
    r = repo.get_run(db, run_id)
    assert r is not None
    return r


def started(db: sqlite3.Connection, tmp_path: Path, chunk: int = 4) -> tuple[ap.Preview, ap.Outcome]:
    ledger(db, tmp_path)
    settings.set_many(db, {ap.CHUNK_KEY: chunk})
    p = ap.dry_run(db, draft_of(db))
    return p, ap.apply(db, p.run.id)


def after_each_chunk(monkeypatch: pytest.MonkeyPatch, then) -> list[int]:  # type: ignore[no-untyped-def]
    """Call `then(conn, run_id, chunks_so_far)` after each chunk is written. Returns the chunk counter."""
    seen: list[int] = []

    def wrapper(conn: sqlite3.Connection, run_id: int, changes, **kw):  # type: ignore[no-untyped-def]
        out = REAL_RECORD(conn, run_id, changes, **kw)
        seen.append(kw["seen"])
        then(conn, run_id, len(seen))
        return out

    monkeypatch.setattr(repo, "record_chunk", wrapper)
    return seen


# starting


def test_an_apply_activates_the_draft_and_leaves_the_rows_to_a_job(db: sqlite3.Connection, tmp_path: Path) -> None:
    before_rows = None
    ledger(db, tmp_path)
    before_rows = table(db)
    p = ap.dry_run(db, draft_of(db))
    out = ap.apply(db, p.run.id)
    assert out.run.state == "running" and out.applied == 0 and table(db) == before_rows
    assert repo.active_info(db).id == p.run.ruleset_id  # type: ignore[union-attr]
    j = only_job(db)
    assert (j.job_type, j.state, j.idempotency_key, j.payload) == (
        "rules.run", "queued", f"rules.run:{out.run.id}", f'{{"run_id": {out.run.id}}}')


def test_the_job_moves_the_rows_to_the_same_end_state_as_a_request_would(db: sqlite3.Connection, tmp_path: Path) -> None:
    p, out = started(db, tmp_path)
    done = runtime().run_one(db)
    assert done is not None and done.state == "succeeded"
    run = run_of(db, out.run.id)
    assert run.state == "completed" and run.rows_seen == 20 and run.rows_changed == p.changed
    assert table(db) == expected_after(tmp_path, B)
    assert svc.status(db).in_sync


def test_with_the_request_flag_nothing_is_queued(db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "JOBS_RULES_APPLY", "request")
    ledger(db, tmp_path)
    out = ap.apply(db, ap.dry_run(db, draft_of(db)).run.id)
    assert out.run.state == "completed" and jobs_repo.list_jobs(db) == []


# a stop, a crash, a cancel


def test_a_shutdown_between_chunks_hands_the_job_back_and_the_next_start_carries_on(
        db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, out = started(db, tmp_path)
    rt = runtime()
    sizes = after_each_chunk(monkeypatch, lambda conn, run_id, n: rt.stopping.set() if n == 2 else None)
    first = rt.run_one(db)
    assert first is not None and first.state == "queued" and first.attempts == 0  # handed back, the attempt refunded
    mid = run_of(db, out.run.id)
    assert mid.state == "running" and mid.rows_seen == 8
    monkeypatch.setattr(repo, "record_chunk", REAL_RECORD)
    ap.recover(db)  # the next start: the run is the job's, so it is left running
    assert run_of(db, out.run.id).state == "running"
    again = runtime().run_one(db)
    assert again is not None and again.state == "succeeded"
    assert run_of(db, out.run.id).state == "completed" and run_of(db, out.run.id).rows_seen == 20
    assert table(db) == expected_after(tmp_path, B) and sizes == [4, 4]


def test_a_start_with_no_job_for_a_running_run_marks_it_failed_so_it_can_be_resumed(db: sqlite3.Connection, tmp_path: Path) -> None:
    _, out = started(db, tmp_path)
    db.execute("UPDATE job SET state = 'cancelled', finished_at = created_at")  # the request died before it could add its job
    assert ap.recover(db) == [out.run.id]
    assert run_of(db, out.run.id).state == "failed"
    resumed = ap.resume(db, out.run.id)
    assert resumed.run.state == "running"
    runtime().run_one(db)
    assert run_of(db, out.run.id).state == "completed" and table(db) == expected_after(tmp_path, B)


def test_cancelling_the_run_stops_the_job_and_the_run_can_be_resumed_as_a_new_job(
        db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, out = started(db, tmp_path)
    after_each_chunk(monkeypatch, lambda conn, run_id, n: ap.cancel(conn, run_id) if n == 1 else None)
    done = runtime().run_one(db)
    assert done is not None and done.state == "succeeded"  # it saw the run was cancelled and stopped
    assert run_of(db, out.run.id).state == "cancelled" and run_of(db, out.run.id).rows_seen == 4
    monkeypatch.setattr(repo, "record_chunk", REAL_RECORD)
    ap.resume(db, out.run.id)
    assert len(jobs_repo.list_jobs(db)) == 2
    runtime().run_one(db)
    assert run_of(db, out.run.id).state == "completed" and table(db) == expected_after(tmp_path, B)


def test_cancelling_the_job_leaves_the_run_cancelled_after_the_chunks_already_written(
        db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, out = started(db, tmp_path)
    rt = runtime()
    after_each_chunk(monkeypatch, lambda conn, run_id, n: svc_jobs.cancel(conn, only_job(conn).id, clock=rt.clock) if n == 1 else None)
    done = rt.run_one(db)
    assert done is not None and done.state == "cancelled"
    run = run_of(db, out.run.id)
    assert run.state == "cancelled" and run.rows_seen == 4  # a chunk is whole or not at all
    monkeypatch.setattr(repo, "record_chunk", REAL_RECORD)
    ap.resume(db, out.run.id)
    runtime().run_one(db)
    assert table(db) == expected_after(tmp_path, B)


def test_a_run_that_was_cancelled_before_its_job_started_is_left_alone(db: sqlite3.Connection, tmp_path: Path) -> None:
    _, out = started(db, tmp_path)
    ap.cancel(db, out.run.id)
    done = runtime().run_one(db)
    assert done is not None and done.state == "succeeded" and run_of(db, out.run.id).rows_seen == 0


def test_a_run_that_fails_is_marked_failed_and_its_job_is_dead_not_retried(
        db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, out = started(db, tmp_path)

    def boom(conn: sqlite3.Connection, run_id: int, n: int) -> None:
        if n == 1:
            monkeypatch.setattr(repo, "record_chunk", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("the disk is on fire")))

    after_each_chunk(monkeypatch, boom)
    done = runtime().run_one(db)
    assert done is not None and done.state == "dead" and done.last_error == "PermanentError" and done.attempts == 1
    run = run_of(db, out.run.id)
    assert run.state == "failed" and run.rows_seen == 4 and run.error
    monkeypatch.setattr(repo, "record_chunk", REAL_RECORD)
    ap.resume(db, out.run.id)  # the key is free again, so a new job
    runtime().run_one(db)
    assert run_of(db, out.run.id).state == "completed" and table(db) == expected_after(tmp_path, B)


def test_a_worker_that_lost_its_lease_writes_no_more_chunks(db: sqlite3.Connection, tmp_path: Path,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    _, out = started(db, tmp_path)
    after_each_chunk(monkeypatch, lambda conn, run_id, n: conn.execute("UPDATE job SET lease_token = lease_token + 1") if n == 1 else None)
    runtime().run_one(db)
    run = run_of(db, out.run.id)
    assert run.state == "running" and run.rows_seen == 4  # the late worker's next chunk was refused
    assert jobs_repo.get(db, only_job(db).id).state == "running"  # type: ignore[union-attr]


def test_a_lease_lost_between_the_check_and_the_chunk_stops_the_chunk_and_does_not_fail_the_run(
        db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, out = started(db, tmp_path)
    real_check, calls = svc_jobs.Context.check, {"n": 0}

    def check_then_lose(self: svc_jobs.Context) -> None:
        real_check(self)
        calls["n"] += 1
        if calls["n"] == 2:
            self.conn.execute("UPDATE job SET lease_token = lease_token + 1")  # taken over just after the check

    monkeypatch.setattr(svc_jobs.Context, "check", check_then_lose)
    runtime().run_one(db)
    run = run_of(db, out.run.id)
    assert run.state == "running" and run.rows_seen == 4 and run.error is None  # not failed, and no second chunk


def test_a_job_added_twice_for_the_same_run_is_one_job(db: sqlite3.Connection, tmp_path: Path) -> None:
    _, out = started(db, tmp_path)
    again, created = svc_jobs.enqueue(db, ap.JOB_TYPE, {"run_id": out.run.id}, key=ap.job_key(out.run.id))
    assert not created and again.id == only_job(db).id


# undo


def test_an_undo_as_a_job_puts_the_rows_back_and_the_previous_rules_in_force(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    original = table(db)
    settings.set_many(db, {ap.CHUNK_KEY: 4})
    out = ap.apply(db, ap.dry_run(db, draft_of(db)).run.id)
    runtime().run_one(db)
    assert table(db) != original
    undo = ap.undo(db, out.run.id)
    assert undo.run.kind == "undo" and undo.run.state == "running"
    done = runtime().run_one(db)
    assert done is not None and done.state == "succeeded"
    assert run_of(db, undo.run.id).state == "completed" and run_of(db, out.run.id).state == "undone"
    assert table(db) == original and repo.active_info(db).id == 1  # type: ignore[union-attr]
