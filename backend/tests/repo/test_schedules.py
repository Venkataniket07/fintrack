"""Work that repeats: slots, the catch-up policies, a slot taken once, no overlap, the tick in the workers and the daily
prune. All data is invented."""

import sqlite3
import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.repo import jobs as jobs_repo
from app.repo import schedules as repo
from app.repo.db import connect
from app.services import jobs as svc
from app.services import jobs_maintenance  # pyright: ignore[reportUnusedImport]  # registers jobs.prune
from app.services import schedules as sched
from app.services.jobs import ManualClock, Runtime
from app.services.schedules import Default

T0 = datetime(2026, 3, 1, 10, 0, tzinfo=UTC)
TYPES = ("demo",)


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    conn = connect(str(tmp_path / "sched.db"))
    yield conn
    conn.close()


def stamp(d: datetime) -> str:
    return jobs_repo.stamp(d)


def make(db: sqlite3.Connection, name: str = "every.minute", *, interval: int | None = 60, daily_at: str | None = None,
         first: datetime = T0, catch_up: str = "run_once", limit: int = 3, job_type: str = "demo") -> repo.Schedule:
    kind = "interval" if interval else "daily_at"
    s, _ = repo.add(db, name, job_type, kind=kind, interval_seconds=interval, daily_at=daily_at, next_run_at=stamp(first),
                    now=stamp(T0), catch_up=catch_up, catch_up_limit=limit)
    return s


def got(db: sqlite3.Connection, name: str = "every.minute") -> repo.Schedule:
    s = repo.get_by_name(db, name)
    assert s is not None
    return s


def jobs_of(db: sqlite3.Connection) -> list[jobs_repo.Job]:
    return sorted(jobs_repo.list_jobs(db), key=lambda j: j.id)


def wait_for(cond, timeout: float = 15.0) -> bool:  # type: ignore[no-untyped-def]
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


# slots


def test_nothing_is_due_before_the_first_slot(db: sqlite3.Connection) -> None:
    s = make(db)
    assert sched.due_slots(s, T0 - timedelta(seconds=1)) == []
    assert sched.tick(db, T0 - timedelta(seconds=1), TYPES) == []
    assert got(db).next_run_at == stamp(T0)


def test_a_slot_on_time_adds_one_job_and_moves_to_the_next_slot(db: sqlite3.Connection) -> None:
    make(db)
    added = sched.tick(db, T0 + timedelta(seconds=5), TYPES)
    assert [n for n, _ in added] == ["every.minute"]
    (j,) = jobs_of(db)
    assert j.job_type == "demo" and j.idempotency_key == f"schedule:{got(db).id}:{stamp(T0)}"
    assert j.payload == '{"slot": "' + stamp(T0) + '"}'
    s = got(db)
    assert s.next_run_at == stamp(T0 + timedelta(minutes=1)) and s.last_run_at == stamp(T0 + timedelta(seconds=5))
    assert sched.tick(db, T0 + timedelta(seconds=30), TYPES) == []  # the next slot is not due yet


def test_slots_stay_on_the_grid_however_late_the_tick_is(db: sqlite3.Connection) -> None:
    make(db, interval=3600, first=T0)
    sched.tick(db, T0 + timedelta(hours=5, minutes=17), TYPES)
    assert got(db).next_run_at == stamp(T0 + timedelta(hours=6))


def test_a_daily_schedule_has_one_slot_a_day_at_its_time(db: sqlite3.Connection) -> None:
    make(db, "daily", interval=None, daily_at="03:30", first=datetime(2026, 3, 2, 3, 30, tzinfo=UTC))
    assert sched.tick(db, datetime(2026, 3, 2, 3, 29, tzinfo=UTC), TYPES) == []
    assert len(sched.tick(db, datetime(2026, 3, 2, 3, 31, tzinfo=UTC), TYPES)) == 1
    assert got(db, "daily").next_run_at == stamp(datetime(2026, 3, 3, 3, 30, tzinfo=UTC))


def test_a_new_schedule_starts_one_interval_or_the_next_time_of_day_from_now() -> None:
    assert sched.first_slot_after("interval", 600, None, T0) == T0 + timedelta(minutes=10)
    assert sched.first_slot_after("daily_at", None, "11:00", T0) == T0.replace(hour=11)
    assert sched.first_slot_after("daily_at", None, "10:00", T0) == T0 + timedelta(days=1)  # today's has just gone
    assert sched.first_slot_after("daily_at", None, "09:59", T0) == T0.replace(hour=9, minute=59) + timedelta(days=1)


def test_a_long_downtime_on_a_short_interval_costs_no_loop() -> None:
    s = repo.Schedule(1, "x", "demo", "{}", "interval", 1, None, "run_bounded", 4, True, stamp(T0), None, stamp(T0))
    later = T0 + timedelta(days=3650)
    assert sched.slot_count(s, later) == 3650 * 86400 + 1
    assert sched.due_slots(s, later) == [later - timedelta(seconds=k) for k in (3, 2, 1, 0)]


# catch-up after downtime


def test_run_once_makes_one_job_for_all_the_slots_that_were_missed(db: sqlite3.Connection) -> None:
    make(db, catch_up="run_once")
    later = T0 + timedelta(minutes=45, seconds=10)
    assert len(sched.tick(db, later, TYPES)) == 1
    (j,) = jobs_of(db)
    assert j.idempotency_key and j.idempotency_key.endswith(stamp(T0 + timedelta(minutes=45)))  # the latest slot
    assert got(db).next_run_at == stamp(T0 + timedelta(minutes=46))


def test_skip_drops_what_was_missed_but_still_runs_a_slot_that_is_recent(db: sqlite3.Connection) -> None:
    make(db, "stale", interval=3600, catch_up="skip")  # its last slot was half an hour ago
    make(db, "fresh", interval=60, catch_up="skip")  # its last slot was ten seconds ago
    later = T0 + timedelta(hours=5, minutes=30, seconds=10)
    added = sched.tick(db, later, TYPES)
    assert [n for n, _ in added] == ["fresh"]
    assert got(db, "stale").next_run_at == stamp(T0 + timedelta(hours=6))  # moved on, nothing run


def test_run_bounded_runs_the_latest_few_missed_slots(db: sqlite3.Connection) -> None:
    make(db, catch_up="run_bounded", limit=3)
    assert len(sched.tick(db, T0 + timedelta(minutes=9, seconds=1), TYPES)) == 3  # ten slots passed
    keys = [j.idempotency_key or "" for j in jobs_of(db)]
    assert [k.split(":", 2)[2] for k in keys] == [stamp(T0 + timedelta(minutes=m)) for m in (7, 8, 9)]
    assert got(db).next_run_at == stamp(T0 + timedelta(minutes=10))


def test_a_restart_after_downtime_is_caught_up_once(tmp_path: Path) -> None:
    path = str(tmp_path / "down.db")
    conn = connect(path)
    make(conn, catch_up="run_once")
    clock = ManualClock(T0 + timedelta(hours=8, seconds=1))
    rt = Runtime(connect_fn=lambda: connect(path), handlers={"demo": lambda ctx: None}, clock=clock, poll_seconds=0.05,
                 schedule_seconds=0.05)
    rt.start()
    try:
        assert wait_for(lambda: [j.state for j in jobs_of(conn)] == ["succeeded"])
        time.sleep(0.3)  # more ticks: nothing more is due
        assert len(jobs_of(conn)) == 1
    finally:
        rt.stop(5)
        conn.close()


# a slot is taken once


def test_a_second_tick_over_the_same_slots_adds_nothing(db: sqlite3.Connection) -> None:
    s = make(db)
    now = T0 + timedelta(seconds=1)
    ((_, first_id),) = [(slot, i) for slot, i in sched.run_slots(db, s, now)]
    db.execute("UPDATE job SET state = 'succeeded', finished_at = ? WHERE id = ?", (stamp(now), first_id))  # already over
    assert sched.run_slots(db, s, now) == []  # it read the schedule before the first tick moved it: the slot is gone
    assert len(jobs_of(db)) == 1


def test_ticks_from_several_connections_at_once_add_each_slot_once(tmp_path: Path) -> None:
    path = str(tmp_path / "race.db")
    setup = connect(path)
    make(setup, "race", interval=60, catch_up="run_bounded", limit=5)
    now = T0 + timedelta(minutes=30, seconds=1)
    start = threading.Barrier(6)
    errors: list[BaseException] = []

    def tick() -> None:
        c = connect(path)
        try:
            start.wait()
            sched.tick(c, now, TYPES)
        except BaseException as e:
            errors.append(e)
        finally:
            c.close()

    threads = [threading.Thread(target=tick) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert errors == []
    keys = [j.idempotency_key for j in jobs_of(setup)]
    assert len(keys) == 5 and len(set(keys)) == 5
    setup.close()


def test_a_clock_set_back_adds_nothing_because_the_next_slot_is_still_ahead(db: sqlite3.Connection) -> None:
    make(db)
    sched.tick(db, T0 + timedelta(minutes=10), TYPES)
    before = len(jobs_of(db))
    assert sched.tick(db, T0 + timedelta(minutes=2), TYPES) == []
    assert len(jobs_of(db)) == before


def test_if_adding_the_job_fails_the_slot_is_kept_for_the_next_tick(db: sqlite3.Connection,
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    make(db)

    def broken(*a: object, **k: object) -> object:
        raise sqlite3.OperationalError("disk full")

    with monkeypatch.context() as m:
        m.setattr(sched.jobs_repo, "enqueue", broken)
        with pytest.raises(sqlite3.OperationalError):
            sched.tick(db, T0 + timedelta(seconds=1), TYPES)
    assert got(db).next_run_at == stamp(T0) and jobs_of(db) == []
    assert len(sched.tick(db, T0 + timedelta(seconds=2), TYPES)) == 1


def test_no_new_job_while_the_last_one_has_not_finished(db: sqlite3.Connection) -> None:
    make(db)
    sched.tick(db, T0 + timedelta(seconds=1), TYPES)
    assert sched.tick(db, T0 + timedelta(minutes=1, seconds=1), TYPES) == []  # still queued: the slot is dropped
    assert len(jobs_of(db)) == 1 and got(db).next_run_at == stamp(T0 + timedelta(minutes=2))
    (j,) = jobs_of(db)
    now = stamp(T0 + timedelta(minutes=2))
    jobs_repo.claim(db, "o:w0", now, jobs_repo.plus(now, 60))
    assert sched.tick(db, T0 + timedelta(minutes=2, seconds=1), TYPES) == []  # running counts too
    db.execute("UPDATE job SET state = 'succeeded', finished_at = ?, lease_owner = NULL, lease_expires_at = NULL WHERE id = ?",
               (now, j.id))
    assert len(sched.tick(db, T0 + timedelta(minutes=3, seconds=1), TYPES)) == 1


def test_a_schedule_whose_number_prefixes_another_is_not_mistaken_for_it(db: sqlite3.Connection) -> None:
    one = make(db, "one")
    for n in range(2, 13):
        make(db, f"s{n}")
    twelve = got(db, "s12")
    assert (one.id, twelve.id) == (1, 12)
    jobs_repo.enqueue(db, "demo", now=stamp(T0), idempotency_key=f"schedule:{twelve.id}:x")
    assert repo.has_unfinished_job(db, twelve.id) and not repo.has_unfinished_job(db, one.id)


# which schedules a tick takes


def test_a_disabled_schedule_and_a_kind_without_a_handler_are_left_alone(db: sqlite3.Connection) -> None:
    make(db, "off")
    make(db, "other", job_type="nobody")
    repo.set_enabled(db, got(db, "off").id, False)
    assert sched.tick(db, T0 + timedelta(minutes=5), TYPES) == []
    assert got(db, "other").next_run_at == stamp(T0)  # kept for when someone registers it
    repo.set_enabled(db, got(db, "off").id, True)
    assert len(sched.tick(db, T0 + timedelta(minutes=5), TYPES)) == 1


def test_the_default_schedules_are_made_once_for_kinds_that_have_a_handler(db: sqlite3.Connection) -> None:
    defaults = [Default("a", "demo", "interval", interval_seconds=600), Default("b", "none", "daily_at", daily_at="01:00")]
    sched.tick(db, T0, TYPES, defaults)
    assert [s.name for s in repo.list_schedules(db)] == ["a"]
    assert got(db, "a").next_run_at == stamp(T0 + timedelta(minutes=10))
    repo.set_enabled(db, got(db, "a").id, False)
    sched.tick(db, T0 + timedelta(hours=1), TYPES, defaults)
    a = got(db, "a")
    assert not a.enabled and a.next_run_at == stamp(T0 + timedelta(minutes=10))  # not remade, not changed


# the workers


def test_a_worker_ticks_while_it_waits_and_the_jobs_it_added_run(tmp_path: Path) -> None:
    path = str(tmp_path / "live.db")
    conn = connect(path)
    ran: list[str] = []
    make(conn, "soon", interval=1, first=datetime.now(UTC) + timedelta(seconds=0.5))
    rt = Runtime(connect_fn=lambda: connect(path), handlers={"demo": lambda ctx: ran.append(str(ctx.payload["slot"]))},
                 poll_seconds=0.05, schedule_seconds=0.05)
    rt.start()
    try:
        assert wait_for(lambda: len(ran) >= 2)
    finally:
        rt.stop(5)
        conn.close()
    assert len(set(ran)) == len(ran)  # every slot once


# the daily prune


def test_the_daily_prune_deletes_old_finished_jobs_and_keeps_the_rest(db: sqlite3.Connection) -> None:
    clock = ManualClock(T0)
    old = T0 - timedelta(days=40)
    for state, when in (("succeeded", old), ("dead", old), ("cancelled", old), ("succeeded", T0 - timedelta(days=5))):
        j, _ = svc.enqueue(db, "x", clock=ManualClock(when))
        db.execute("UPDATE job SET state = ?, finished_at = ? WHERE id = ?", (state, stamp(when), j.id))
    waiting, _ = svc.enqueue(db, "x", clock=ManualClock(old))  # old but not finished
    prune, _ = svc.enqueue(db, "jobs.prune", clock=clock)
    rt = Runtime(handlers={"jobs.prune": svc.HANDLERS["jobs.prune"]}, clock=clock)
    done = rt.run_one(db)
    assert done is not None and done.id == prune.id and done.state == "succeeded"
    left = {j.id: j.state for j in jobs_repo.list_jobs(db)}
    assert len(left) == 3 and waiting.id in left and prune.id in left
    assert sorted(left.values()) == ["queued", "succeeded", "succeeded"]
    assert db.execute("SELECT count(*) FROM job_event WHERE job_id NOT IN (SELECT id FROM job)").fetchone()[0] == 0


def test_a_handler_reads_the_time_from_the_runtime_clock(db: sqlite3.Connection) -> None:
    seen: list[datetime] = []
    clock = ManualClock(T0)
    rt = Runtime(handlers={"t": lambda ctx: seen.append(ctx.now())}, clock=clock)
    svc.enqueue(db, "t", clock=clock)
    rt.run_one(db)
    assert seen == [T0]
