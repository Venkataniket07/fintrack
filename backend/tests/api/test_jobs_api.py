"""/api/jobs: the queue as the Jobs page reads it, and the three things a person can do to it. Jobs are run by hand with a
Runtime. All data is invented."""

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import config
from app.repo import jobs as repo
from app.repo import schedules as sched_repo
from app.services import imports, rules_apply
from app.services import jobs as svc
from app.services import schedules as sched
from app.services.jobs import ManualClock, PermanentError, RetryableError, Runtime
from tests.repo.rules_support import B, ledger, rs


def ahead() -> ManualClock:
    """Just ahead of the real time, which is when `svc.enqueue` stamps a job."""
    return ManualClock(datetime.now(UTC) + timedelta(minutes=1))


def add(db: sqlite3.Connection, job_type: str = "test.job", payload: dict[str, object] | None = None, key: str | None = None) -> int:
    return svc.enqueue(db, job_type, payload or {}, key=key)[0].id


def run(db: sqlite3.Connection, job_type: str, fn: Any = lambda ctx: None) -> repo.Job:
    done = Runtime(handlers={job_type: fn}, clock=ahead(), retry_at=svc.backoff).run_one(db)
    assert done is not None
    return done


def boom(error: type[Exception]) -> Any:
    def handler(ctx: svc.Context) -> None:
        raise error("nope")
    return handler


def listing(client: TestClient, **params: Any) -> dict[str, Any]:
    r = client.get("/api/jobs", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def detail(r: Any) -> dict[str, Any]:
    return r.json()["detail"]


# access


def test_every_route_needs_a_session(anon: TestClient) -> None:
    for method, path in (("get", "/api/jobs"), ("get", "/api/jobs/1"), ("post", "/api/jobs/1/cancel"), ("post", "/api/jobs/1/retry"),
                         ("get", "/api/jobs/schedules"), ("put", "/api/jobs/schedules/1")):
        assert getattr(anon, method)(path).status_code == 401, (method, path)


# the list


def test_an_empty_queue_has_zero_counts_and_says_whether_the_workers_run(client: TestClient) -> None:
    out = listing(client)
    assert out["jobs"] == [] and out["running"] is False
    assert out["counts"] == {"all": 0, "queued": 0, "running": 0, "succeeded": 0, "cancelled": 0, "dead": 0}
    with client:  # the app's own start-up starts the workers
        assert listing(client)["running"] is True


def test_the_list_is_newest_first_with_a_count_for_every_state(client: TestClient, db: sqlite3.Connection) -> None:
    ok, bad, waiting = add(db, "test.a"), add(db, "test.b"), add(db, "test.c")
    run(db, "test.a")
    run(db, "test.b", boom(PermanentError))
    out = listing(client)
    assert [j["id"] for j in out["jobs"]] == [waiting, bad, ok]
    assert out["counts"] == {"all": 3, "queued": 1, "running": 0, "succeeded": 1, "cancelled": 0, "dead": 1}
    assert [(j["id"], j["state"]) for j in out["jobs"]] == [(waiting, "queued"), (bad, "dead"), (ok, "succeeded")]


def test_the_list_can_be_cut_by_state_and_by_kind_but_the_counts_stay_whole(client: TestClient, db: sqlite3.Connection) -> None:
    a, b = add(db, "test.a"), add(db, "test.b")
    run(db, "test.a")
    only = listing(client, state="succeeded")
    assert [j["id"] for j in only["jobs"]] == [a] and only["counts"]["all"] == 2
    assert [j["id"] for j in listing(client, kind="test.b")["jobs"]] == [b]
    assert listing(client, state="dead")["jobs"] == []


def test_a_state_that_does_not_exist_or_a_limit_out_of_range_is_refused(client: TestClient) -> None:
    for params in ({"state": "stuck"}, {"limit": 0}, {"limit": 201}):
        assert client.get("/api/jobs", params=params).status_code == 422, params


def test_the_limit_caps_the_rows(client: TestClient, db: sqlite3.Connection) -> None:
    for _ in range(5):
        add(db)
    out = listing(client, limit=2)
    assert len(out["jobs"]) == 2 and out["counts"]["all"] == 5


def test_a_job_says_what_it_is_in_words(client: TestClient, db: sqlite3.Connection) -> None:
    prune = add(db, "jobs.prune")
    other = add(db, "some.future.kind")
    by_id = {j["id"]: j for j in listing(client)["jobs"]}
    assert (by_id[prune]["kind"], by_id[prune]["title"]) == ("Housekeeping", "Remove finished jobs older than 30 days")
    assert (by_id[other]["kind"], by_id[other]["title"]) == ("some.future.kind", "some.future.kind")  # nothing is hidden
    assert by_id[prune]["progress"] is None


def test_a_failure_shows_its_kind_and_never_its_text(client: TestClient, db: sqlite3.Connection) -> None:
    job_id = add(db)
    run(db, "test.job", boom(PermanentError))
    j = listing(client)["jobs"][0]
    assert j["id"] == job_id and j["last_error"] == "PermanentError" and "nope" not in str(j)


# progress


def test_the_steps_after_an_import_show_how_many_have_finished(client: TestClient, db: sqlite3.Connection,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [lambda c, i: True] * 3)

    def one_step_then_fail(ctx: svc.Context) -> None:
        ctx.save({"done": ["0:a"]})
        raise RetryableError("again")

    add(db, "import.after", {"import_id": 7}, key="import.after:7")
    run(db, "import.after", one_step_then_fail)
    j = listing(client)["jobs"][0]
    assert j["title"] == "Steps after import 7" and j["kind"] == "After an import"
    assert j["progress"] == {"done": 1, "total": 3, "unit": "steps"}


def test_a_finished_run_of_the_steps_counts_them_all_done(client: TestClient, db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(imports, "POST_UNDO_HOOKS", [lambda c, i: True] * 2)
    job_id = add(db, "import.undo_hooks", {"import_id": 8})
    run(db, "import.undo_hooks")
    j = client.get(f"/api/jobs/{job_id}").json()["job"]
    assert j["title"] == "Steps after undoing import 8" and j["progress"] == {"done": 2, "total": 2, "unit": "steps"}


@pytest.fixture
def rules_world(db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "oracle").mkdir()
    ledger(db, tmp_path)
    monkeypatch.setattr(config, "JOBS_RULES_APPLY", "jobs")


def start_apply(client: TestClient) -> int:
    d = client.post("/api/rules/drafts", json={}).json()
    d = client.put(f"/api/rules/{d['id']}", json={"ruleset": rs(B).model_dump(mode="json"), "expected_revision": d["revision"]}).json()
    p = client.post(f"/api/rules/{d['id']}/dry-run").json()
    return client.post("/api/rules/apply", json={"dry_run_id": p["run"]["id"]}).json()["run"]["id"]


def test_an_apply_as_a_job_shows_the_rows_checked_out_of_the_rows_in_the_preview(
        client: TestClient, db: sqlite3.Connection, rules_world: None) -> None:
    run_id = start_apply(client)
    before = listing(client)["jobs"][0]
    assert before["title"] == "Apply version 2" and before["kind"] == "Applying rules" and before["state"] == "queued"
    assert before["progress"] == {"done": 0, "total": 20, "unit": "transactions"}
    done = run(db, rules_apply.JOB_TYPE, svc.HANDLERS[rules_apply.JOB_TYPE])
    assert done.state == "succeeded"
    after = client.get(f"/api/jobs/{done.id}").json()["job"]
    assert after["progress"] == {"done": 20, "total": 20, "unit": "transactions"}
    assert client.get(f"/api/rules/runs/{run_id}").json()["state"] == "completed"


def test_an_undo_as_a_job_counts_against_the_rows_the_apply_changed(client: TestClient, db: sqlite3.Connection, rules_world: None) -> None:
    run_id = start_apply(client)
    run(db, rules_apply.JOB_TYPE, svc.HANDLERS[rules_apply.JOB_TYPE])
    assert client.post(f"/api/rules/runs/{run_id}/undo", json={}).status_code == 200
    j = listing(client)["jobs"][0]
    assert j["title"] == "Undo of version 2" and j["progress"] == {"done": 0, "total": 12, "unit": "transactions"}


# one job


def test_one_job_has_its_history_in_order_and_in_words(client: TestClient, db: sqlite3.Connection) -> None:
    job_id = add(db)
    run(db, "test.job", boom(RetryableError))
    body = client.get(f"/api/jobs/{job_id}").json()
    assert body["job"]["id"] == job_id and body["job"]["state"] == "queued" and body["job"]["attempts"] == 1
    assert [e["text"] for e in body["events"]] == ["Added", "Started, try 1", "Failed, will try again"]
    assert all(e["at"] for e in body["events"])


def test_a_job_that_gave_up_says_so_in_its_history(client: TestClient, db: sqlite3.Connection) -> None:
    job_id = add(db)
    run(db, "test.job", boom(PermanentError))
    assert [e["text"] for e in client.get(f"/api/jobs/{job_id}").json()["events"]][-1] == "Gave up"


def test_a_job_that_is_not_there_is_a_404(client: TestClient) -> None:
    for method, path in (("get", "/api/jobs/99"), ("post", "/api/jobs/99/cancel"), ("post", "/api/jobs/99/retry")):
        r = getattr(client, method)(path)
        assert r.status_code == 404 and detail(r)["code"] == "job_not_found", path


# cancel and retry


def test_cancelling_a_waiting_job_stops_it_at_once(client: TestClient, db: sqlite3.Connection) -> None:
    job_id = add(db)
    r = client.post(f"/api/jobs/{job_id}/cancel")
    assert r.status_code == 200 and r.json()["job"]["state"] == "cancelled"
    assert r.json()["events"][-1]["text"] == "Stopped"


def test_cancelling_a_running_job_only_asks_it_to_stop(client: TestClient, db: sqlite3.Connection) -> None:
    job_id = add(db)
    now = repo.stamp(datetime.now(UTC) + timedelta(minutes=1))
    assert repo.claim(db, "boot:w0", now, repo.plus(now, 60), ("test.job",)) is not None
    first = client.post(f"/api/jobs/{job_id}/cancel").json()
    assert first["job"]["state"] == "running" and first["job"]["cancel_requested"] is True
    assert [e["text"] for e in first["events"]][-1] == "Stop asked for"
    again = client.post(f"/api/jobs/{job_id}/cancel").json()
    assert len(again["events"]) == len(first["events"])  # asking twice is not two events


def test_cancelling_a_finished_job_is_refused(client: TestClient, db: sqlite3.Connection) -> None:
    job_id = add(db)
    run(db, "test.job")
    r = client.post(f"/api/jobs/{job_id}/cancel")
    assert r.status_code == 409 and detail(r)["code"] == "job_finished"


def test_a_job_that_gave_up_can_be_tried_again_from_the_start(client: TestClient, db: sqlite3.Connection) -> None:
    job_id = add(db)
    run(db, "test.job", boom(PermanentError))
    r = client.post(f"/api/jobs/{job_id}/retry")
    assert r.status_code == 200
    j = r.json()["job"]
    assert j["state"] == "queued" and j["attempts"] == 0 and j["last_error"] is None and j["finished_at"] is None
    assert r.json()["events"][-1]["text"] == "Tried again by hand"


def test_a_stopped_job_can_be_tried_again(client: TestClient, db: sqlite3.Connection) -> None:
    job_id = add(db)
    client.post(f"/api/jobs/{job_id}/cancel")
    assert client.post(f"/api/jobs/{job_id}/retry").json()["job"]["state"] == "queued"


def test_only_a_job_that_gave_up_or_was_stopped_can_be_tried_again(client: TestClient, db: sqlite3.Connection) -> None:
    waiting, ok = add(db, "test.a"), add(db, "test.b")
    run(db, "test.b")
    for job_id in (waiting, ok):
        r = client.post(f"/api/jobs/{job_id}/retry")
        assert r.status_code == 409 and detail(r)["code"] == "job_not_retryable", job_id


def test_a_retry_is_refused_while_another_job_holds_the_same_key(client: TestClient, db: sqlite3.Connection) -> None:
    first = add(db, key="same")
    client.post(f"/api/jobs/{first}/cancel")
    add(db, key="same")
    r = client.post(f"/api/jobs/{first}/retry")
    assert r.status_code == 409 and detail(r)["code"] == "key_in_use"


def test_a_rules_job_is_resumed_on_the_rules_page_not_retried_here(client: TestClient, db: sqlite3.Connection, rules_world: None) -> None:
    start_apply(client)
    job = listing(client)["jobs"][0]
    assert job["cancellable"] is True and job["retryable"] is False
    client.post(f"/api/jobs/{job['id']}/cancel")
    stopped = client.get(f"/api/jobs/{job['id']}").json()["job"]
    assert stopped["state"] == "cancelled" and stopped["retryable"] is False and stopped["cancellable"] is False
    r = client.post(f"/api/jobs/{job['id']}/retry")
    assert r.status_code == 409 and detail(r)["code"] == "job_not_retryable" and "Rules" in detail(r)["message"]


def test_what_a_person_can_do_is_said_on_every_job(client: TestClient, db: sqlite3.Connection) -> None:
    a, b, c = add(db, "test.a"), add(db, "test.b"), add(db, "test.c")
    run(db, "test.a")
    run(db, "test.b", boom(PermanentError))
    by_id = {j["id"]: j for j in listing(client)["jobs"]}
    assert [(by_id[i]["cancellable"], by_id[i]["retryable"]) for i in (c, b, a)] == [(True, False), (False, True), (False, False)]


# schedules


def test_the_schedules_are_listed_with_what_they_do_and_when(client: TestClient, db: sqlite3.Connection) -> None:
    now = datetime.now(UTC)
    sched.ensure_defaults(db, now, ["jobs.prune"])
    (s,) = client.get("/api/jobs/schedules").json()["schedules"]
    assert (s["name"], s["title"], s["kind"], s["daily_at"], s["catch_up"], s["enabled"]) == (
        "jobs.prune", "Housekeeping", "daily_at", "03:30", "run_once", True)
    assert s["about"] == "Removes finished jobs older than 30 days" and s["interval_seconds"] is None
    assert s["next_run_at"] > now.isoformat() and s["last_run_at"] is None


def test_a_schedule_can_be_switched_off_and_on(client: TestClient, db: sqlite3.Connection) -> None:
    sched.ensure_defaults(db, datetime.now(UTC), ["jobs.prune"])
    s = client.get("/api/jobs/schedules").json()["schedules"][0]
    off = client.put(f"/api/jobs/schedules/{s['id']}", json={"enabled": False})
    assert off.status_code == 200 and off.json()["enabled"] is False
    assert sched_repo.get(db, s["id"]).enabled is False  # type: ignore[union-attr]
    assert client.put(f"/api/jobs/schedules/{s['id']}", json={"enabled": True}).json()["enabled"] is True


def test_a_schedule_that_is_not_there_or_a_body_without_enabled_is_refused(client: TestClient, db: sqlite3.Connection) -> None:
    r = client.put("/api/jobs/schedules/99", json={"enabled": False})
    assert r.status_code == 404 and detail(r)["code"] == "schedule_not_found"
    sched.ensure_defaults(db, datetime.now(UTC), ["jobs.prune"])
    assert client.put("/api/jobs/schedules/1", json={}).status_code == 422
