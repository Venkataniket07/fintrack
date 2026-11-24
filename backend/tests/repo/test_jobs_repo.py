"""repo/jobs.py: every state change of a job, with its event, on an injected clock. All data is invented."""

import json
import sqlite3
from datetime import UTC, datetime

import pytest

from app.repo import jobs
from app.repo.jobs import KeyInUse, LeaseLost

T0 = datetime(2026, 11, 24, 10, 0, 0, tzinfo=UTC)


def at(seconds: float = 0) -> str:
    return jobs.plus(jobs.stamp(T0), seconds)


def make(db: sqlite3.Connection, **kw: object) -> jobs.Job:
    job, created = jobs.enqueue(db, "demo", kw.pop("payload", {"n": 1}), now=at(0), **kw)  # type: ignore[arg-type]
    assert created
    return job


def take(db: sqlite3.Connection, now: float = 0, owner: str = "boot-a:w1", lease: float = 60) -> jobs.Job:
    got = jobs.claim(db, owner, at(now), at(now + lease))
    assert got is not None
    return got


def events(db: sqlite3.Connection, job_id: int) -> list[tuple[str | None, str, str]]:
    return [(e.from_state, e.to_state, e.event) for e in jobs.events(db, job_id)]


# enqueue


def test_a_new_job_is_queued_with_its_payload_and_an_event(db: sqlite3.Connection) -> None:
    j = make(db, payload={"import_id": 7}, priority=2, max_attempts=5)
    assert (j.state, j.attempts, j.max_attempts, j.priority, j.lease_token, j.run_after) == ("queued", 0, 5, 2, 0, at(0))
    assert json.loads(j.payload) == {"import_id": 7} and j.checkpoint is None and not j.cancel_requested
    assert events(db, j.id) == [(None, "queued", "enqueued")]


def test_a_key_adds_one_job_while_it_waits_or_runs(db: sqlite3.Connection) -> None:
    a, made = jobs.enqueue(db, "demo", now=at(0), idempotency_key="import.after:7")
    b, again = jobs.enqueue(db, "demo", now=at(1), idempotency_key="import.after:7")
    assert made and not again and b.id == a.id
    take(db)
    c, third = jobs.enqueue(db, "demo", now=at(2), idempotency_key="import.after:7")
    assert not third and c.id == a.id and c.state == "running"  # still the same work
    jobs.succeed(db, a.id, c.lease_token, at(3))
    d, fourth = jobs.enqueue(db, "demo", now=at(4), idempotency_key="import.after:7")
    assert fourth and d.id != a.id  # the first is over, so the work can be asked for again


# claim


def test_a_claim_takes_a_due_job_under_a_new_lease_and_counts_the_attempt(db: sqlite3.Connection) -> None:
    j = make(db)
    got = take(db, owner="boot-a:w1", lease=60)
    assert (got.id, got.state, got.attempts, got.lease_token, got.lease_owner) == (j.id, "running", 1, 1, "boot-a:w1")
    assert (got.lease_expires_at, got.heartbeat_at, got.started_at) == (at(60), at(0), at(0))
    assert jobs.claim(db, "boot-a:w2", at(1), at(61)) is None  # nothing else is waiting
    assert events(db, j.id)[-1] == ("queued", "running", "claimed")


def test_a_job_is_claimed_when_it_is_due_and_not_before(db: sqlite3.Connection) -> None:
    make(db, run_after=at(30))
    assert jobs.claim(db, "o", at(29), at(89)) is None
    assert jobs.claim(db, "o", at(30), at(90)) is not None


def test_the_highest_priority_goes_first_then_the_earliest_due_then_the_oldest(db: sqlite3.Connection) -> None:
    low = make(db)
    late = make(db, priority=5, run_after=at(10))
    soon = make(db, priority=5, run_after=at(5))
    same_a = make(db, priority=5, run_after=at(5))
    order = [jobs.claim(db, "o", at(20), at(80)).id for _ in range(4)]  # type: ignore[union-attr]
    assert order == [soon.id, same_a.id, late.id, low.id]


def test_a_claim_can_be_limited_to_the_kinds_a_worker_knows(db: sqlite3.Connection) -> None:
    jobs.enqueue(db, "other", now=at(0))
    wanted, _ = jobs.enqueue(db, "demo", now=at(0))
    assert jobs.claim(db, "o", at(1), at(61), []) is None
    got = jobs.claim(db, "o", at(1), at(61), ["demo", "unknown"])
    assert got is not None and got.id == wanted.id


def test_each_claim_makes_a_new_token(db: sqlite3.Connection) -> None:
    j = make(db, max_attempts=3)
    first = take(db, 0)
    jobs.fail(db, j.id, first.lease_token, at(1), "boom", retry_at=at(2))
    second = take(db, 2)
    assert (first.lease_token, second.lease_token, second.attempts) == (1, 2, 2)


# the worker's writes


def test_a_checkpoint_and_a_heartbeat_are_saved_for_the_holder(db: sqlite3.Connection) -> None:
    j = take_one(db)
    jobs.save_checkpoint(db, j.id, j.lease_token, {"step": 2}, at(5))
    jobs.heartbeat(db, j.id, j.lease_token, at(10), at(70))
    now = jobs.get(db, j.id)
    assert now is not None and json.loads(now.checkpoint or "") == {"step": 2}
    assert (now.heartbeat_at, now.lease_expires_at) == (at(10), at(70))


def take_one(db: sqlite3.Connection) -> jobs.Job:
    make(db)
    return take(db)


def test_a_worker_that_does_not_hold_the_lease_can_do_nothing(db: sqlite3.Connection) -> None:
    j = take_one(db)
    wrong = j.lease_token + 1
    for call in (lambda: jobs.check_lease(db, j.id, wrong, at(1)), lambda: jobs.heartbeat(db, j.id, wrong, at(1), at(61)),
                 lambda: jobs.save_checkpoint(db, j.id, wrong, {}, at(1)), lambda: jobs.succeed(db, j.id, wrong, at(1)),
                 lambda: jobs.fail(db, j.id, wrong, at(1), "x", retry_at=at(2)), lambda: jobs.release(db, j.id, wrong, at(1)),
                 lambda: jobs.acknowledge_cancel(db, j.id, wrong, at(1))):
        with pytest.raises(LeaseLost):
            call()
    held = jobs.get(db, j.id)
    assert held is not None and held.state == "running" and held.checkpoint is None  # nothing was changed


def test_a_finished_job_cannot_be_written_to(db: sqlite3.Connection) -> None:
    j = take_one(db)
    jobs.succeed(db, j.id, j.lease_token, at(5))
    with pytest.raises(LeaseLost):
        jobs.check_lease(db, j.id, j.lease_token, at(6))
    with pytest.raises(LeaseLost):
        jobs.succeed(db, j.id, j.lease_token, at(6))


def test_succeeding_ends_the_job_and_leaves_no_lease(db: sqlite3.Connection) -> None:
    j = take_one(db)
    done = jobs.succeed(db, j.id, j.lease_token, at(5))
    assert (done.state, done.finished_at, done.lease_owner, done.lease_expires_at) == ("succeeded", at(5), None, None)
    assert events(db, j.id)[-1] == ("running", "succeeded", "succeeded")


# failing and retrying


def test_a_failure_with_attempts_left_waits_for_its_retry_time(db: sqlite3.Connection) -> None:
    j = take_one(db)
    back = jobs.fail(db, j.id, j.lease_token, at(1), "busy", retry_at=at(6))
    assert (back.state, back.run_after, back.attempts, back.last_error, back.lease_owner) == ("queued", at(6), 1, "busy", None)
    assert jobs.claim(db, "o", at(5), at(65)) is None
    assert jobs.claim(db, "o", at(6), at(66)) is not None
    assert events(db, j.id) == [(None, "queued", "enqueued"), ("queued", "running", "claimed"),
                                ("running", "queued", "retry_wait"), ("queued", "running", "claimed")]


def test_the_last_attempt_that_fails_is_dead(db: sqlite3.Connection) -> None:
    j = make(db, max_attempts=2)
    first = take(db, 0)
    jobs.fail(db, j.id, first.lease_token, at(1), "boom", retry_at=at(2))
    second = take(db, 2)
    dead = jobs.fail(db, j.id, second.lease_token, at(3), "boom", retry_at=at(4))
    assert (dead.state, dead.attempts, dead.finished_at, dead.last_error) == ("dead", 2, at(3), "boom")
    assert jobs.claim(db, "o", at(100), at(160)) is None


def test_a_failure_with_no_retry_time_is_dead_at_once(db: sqlite3.Connection) -> None:
    j = take_one(db)
    assert jobs.fail(db, j.id, j.lease_token, at(1), "bad_input", retry_at=None).state == "dead"


def test_an_error_is_kept_short(db: sqlite3.Connection) -> None:
    j = take_one(db)
    assert len(jobs.fail(db, j.id, j.lease_token, at(1), "x" * 500, retry_at=None).last_error or "") == 200


def test_a_dead_or_cancelled_job_can_be_retried_with_its_attempts_reset(db: sqlite3.Connection) -> None:
    j = make(db, max_attempts=1)
    got = take(db)
    jobs.fail(db, j.id, got.lease_token, at(1), "boom", retry_at=at(2))
    back = jobs.retry(db, j.id, at(10))
    assert back is not None and (back.state, back.attempts, back.last_error, back.finished_at, back.run_after) == (
        "queued", 0, None, None, at(10))
    assert events(db, j.id)[-1] == ("dead", "queued", "retried")
    jobs.cancel(db, j.id, at(11))
    assert jobs.retry(db, j.id, at(12)) is not None


def test_only_a_dead_or_cancelled_job_is_retried(db: sqlite3.Connection) -> None:
    j = make(db)
    assert jobs.retry(db, j.id, at(1)) is None  # queued
    got = take(db)
    assert jobs.retry(db, j.id, at(1)) is None  # running
    jobs.succeed(db, j.id, got.lease_token, at(2))
    assert jobs.retry(db, j.id, at(3)) is None  # succeeded
    assert jobs.retry(db, 999, at(3)) is None


def test_a_retry_is_refused_while_another_job_holds_the_key(db: sqlite3.Connection) -> None:
    a, _ = jobs.enqueue(db, "demo", now=at(0), idempotency_key="k")
    jobs.cancel(db, a.id, at(1))
    b, _ = jobs.enqueue(db, "demo", now=at(2), idempotency_key="k")
    with pytest.raises(KeyInUse):
        jobs.retry(db, a.id, at(3))
    after = jobs.get(db, a.id)
    assert after is not None and after.state == "cancelled" and b.state == "queued"


# cancelling


def test_a_queued_job_is_cancelled_at_once(db: sqlite3.Connection) -> None:
    j = make(db)
    gone = jobs.cancel(db, j.id, at(1))
    assert gone is not None and (gone.state, gone.finished_at) == ("cancelled", at(1))
    assert jobs.claim(db, "o", at(2), at(62)) is None
    assert events(db, j.id)[-1] == ("queued", "cancelled", "cancelled")


def test_a_running_job_is_asked_to_stop_and_stops_when_its_handler_says_so(db: sqlite3.Connection) -> None:
    j = take_one(db)
    asked = jobs.cancel(db, j.id, at(1))
    assert asked is not None and asked.state == "running" and asked.cancel_requested
    assert jobs.cancel(db, j.id, at(2)) is not None and len(jobs.events(db, j.id)) == 3  # a second ask adds no event
    stopped = jobs.acknowledge_cancel(db, j.id, j.lease_token, at(3))
    assert (stopped.state, stopped.cancel_requested, stopped.lease_owner) == ("cancelled", False, None)


def test_acknowledging_when_no_cancel_was_asked_changes_nothing(db: sqlite3.Connection) -> None:
    j = take_one(db)
    assert jobs.acknowledge_cancel(db, j.id, j.lease_token, at(1)).state == "running"


def test_a_job_that_finishes_anyway_is_succeeded_not_cancelled(db: sqlite3.Connection) -> None:
    j = take_one(db)
    jobs.cancel(db, j.id, at(1))
    done = jobs.succeed(db, j.id, j.lease_token, at(2))
    assert done.state == "succeeded" and not done.cancel_requested


def test_a_cancel_asked_for_wins_over_a_retry_or_a_release(db: sqlite3.Connection) -> None:
    a = take_one(db)
    jobs.cancel(db, a.id, at(1))
    assert jobs.fail(db, a.id, a.lease_token, at(2), "boom", retry_at=at(3)).state == "cancelled"
    b = make(db)
    got = take(db, 5)
    assert got.id == b.id
    jobs.cancel(db, b.id, at(6))
    assert jobs.release(db, b.id, got.lease_token, at(7)).state == "cancelled"


def test_a_finished_job_is_left_alone_by_a_cancel(db: sqlite3.Connection) -> None:
    j = take_one(db)
    jobs.succeed(db, j.id, j.lease_token, at(1))
    done = jobs.cancel(db, j.id, at(2))
    assert done is not None and done.state == "succeeded"
    assert jobs.cancel(db, 999, at(2)) is None


# releasing, and taking back what a dead worker held


def test_releasing_gives_the_job_back_at_once_and_refunds_the_attempt(db: sqlite3.Connection) -> None:
    j = take_one(db)
    back = jobs.release(db, j.id, j.lease_token, at(5))
    assert (back.state, back.attempts, back.run_after) == ("queued", 0, at(5))
    assert events(db, j.id)[-1] == ("running", "queued", "released")


def test_an_expired_lease_is_taken_back_and_the_attempt_stays_counted(db: sqlite3.Connection) -> None:
    j = take_one(db)  # lease ends at 60
    assert jobs.reap(db, at(60)) == []  # not yet: the lease ends after 60
    assert jobs.reap(db, at(61)) == [(j.id, "queued")]
    back = jobs.get(db, j.id)
    assert back is not None and (back.state, back.attempts, back.last_error, back.lease_owner) == ("queued", 1, "lease_expired", None)
    assert events(db, j.id)[-1] == ("running", "queued", "lease_expired")


def test_a_job_whose_attempts_are_all_spent_is_dead_when_its_lease_expires(db: sqlite3.Connection) -> None:
    j = make(db, max_attempts=1)
    take(db)
    assert jobs.reap(db, at(61)) == [(j.id, "dead")]


def test_a_lease_that_is_kept_alive_is_not_taken_back(db: sqlite3.Connection) -> None:
    j = take_one(db)
    jobs.heartbeat(db, j.id, j.lease_token, at(50), at(110))
    assert jobs.reap(db, at(100)) == []
    assert jobs.reap(db, at(111)) == [(j.id, "queued")]


def test_an_expired_job_with_a_cancel_asked_for_is_cancelled(db: sqlite3.Connection) -> None:
    j = take_one(db)
    jobs.cancel(db, j.id, at(1))
    assert jobs.reap(db, at(61)) == [(j.id, "cancelled")]


def test_startup_recovery_takes_back_jobs_held_by_another_boot_whatever_their_lease_says(db: sqlite3.Connection) -> None:
    make(db)
    make(db)
    old = take(db, owner="boot-old:w1", lease=3600)
    mine = take(db, owner="boot-new:w1", lease=3600)
    assert jobs.recover(db, at(1), "boot-new:") == [(old.id, "queued")]
    held = jobs.get(db, mine.id)
    assert held is not None and held.state == "running"
    back = jobs.get(db, old.id)
    assert back is not None and back.last_error == "process_ended" and back.attempts == 1


def test_recovery_treats_an_owner_with_odd_characters_literally(db: sqlite3.Connection) -> None:
    make(db)
    take(db, owner="b%o_o:w1")
    assert jobs.recover(db, at(1), "b%o_o:") == []
    assert len(jobs.recover(db, at(1), "other:")) == 1


# reading


def test_jobs_are_listed_newest_first_and_counted_by_state(db: sqlite3.Connection) -> None:
    a, b, c = make(db), make(db), make(db)
    got = take(db)
    jobs.succeed(db, got.id, got.lease_token, at(1))
    assert [j.id for j in jobs.list_jobs(db)] == [c.id, b.id, a.id]
    assert [j.id for j in jobs.list_jobs(db, "queued", 1)] == [c.id]
    assert jobs.count_by_state(db) == {"queued": 2, "succeeded": 1}
    assert jobs.get(db, 999) is None


def test_the_time_form_sorts_as_time(db: sqlite3.Connection) -> None:
    stamps = [at(s) for s in (0, 0.000001, 0.5, 1, 59.999999, 60, 3600, 86400)]
    assert stamps == sorted(stamps)
    assert jobs.stamp(datetime(2026, 1, 1, 5, 30, tzinfo=UTC)) == "2026-01-01T05:30:00.000000+00:00"
