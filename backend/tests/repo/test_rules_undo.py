"""services/rules_apply: undo, pruning of the change logs, and recovery of a run a restart cut short. All data is invented."""

import sqlite3
from pathlib import Path

import pytest

from app.repo import rules as repo
from app.repo import settings
from app.services import rules as svc
from app.services import rules_apply as ap
from tests.repo.rules_support import B, C, active_id, categories_of, ledger, rs, table

REAL_RECORD = repo.record_chunk


def applied(db: sqlite3.Connection, text: str = B) -> ap.Outcome:
    d = svc.new_draft(db)
    d = svc.edit_draft(db, d.id, rs(text), expected_revision=d.revision)
    return ap.apply(db, ap.dry_run(db, d.id).run.id)


def stop_undo_after(monkeypatch: pytest.MonkeyPatch, chunks: int) -> None:
    n = {"c": 0}

    def wrapper(conn: sqlite3.Connection, run_id: int, changes, **kw):  # type: ignore[no-untyped-def]
        run = repo.get_run(conn, run_id)
        if run is not None and run.kind == "undo":
            if n["c"] >= chunks:
                raise RuntimeError("stop")
            n["c"] += 1
        return REAL_RECORD(conn, run_id, changes, **kw)

    monkeypatch.setattr(repo, "record_chunk", wrapper)


# undo


def test_an_undo_gives_back_exactly_the_rows_the_apply_changed(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    start = table(db)
    out = applied(db)
    assert table(db) != start
    u = ap.undo(db, out.run.id)
    assert table(db) == start
    assert (u.run.kind, u.run.state, u.run.undoes_run_id) == ("undo", "completed", out.run.id)
    assert (u.applied, u.stale) == (out.applied, 0)
    assert repo.get_run(db, out.run.id).state == "undone"  # type: ignore[union-attr]
    assert repo.active_run(db) is None


def test_an_undo_puts_the_previous_rules_back_in_force_and_says_the_rows_are_on_them(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    out = applied(db)
    assert active_id(db) == out.run.ruleset_id
    ap.undo(db, out.run.id)
    assert active_id(db) == out.run.from_ruleset_id == 1
    st = svc.status(db)
    assert st.applied_id == 1 and st.in_sync


def test_an_undo_can_leave_the_rules_as_they_are(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    out = applied(db)
    ap.undo(db, out.run.id, reactivate=False)
    assert active_id(db) == out.run.ruleset_id
    st = svc.status(db)
    assert st.applied_id == 1 and not st.in_sync  # the rows are back on v1 while v2 is what new rows get


def test_the_previous_rules_are_not_put_back_over_newer_ones(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    out = applied(db)
    newer = svc.new_draft(db)
    svc.activate(db, newer.id)
    u = ap.undo(db, out.run.id)
    assert u.run.state == "completed" and active_id(db) == newer.id


def test_rows_changed_since_are_skipped_as_conflicts_and_the_apply_is_partly_undone(db: sqlite3.Connection, tmp_path: Path) -> None:
    ids = ledger(db, tmp_path)
    out = applied(db)
    db.execute("UPDATE \"transaction\" SET category_key = 'rent', category_source = 'manual' WHERE id = ?", (ids[1],))
    db.execute("UPDATE \"transaction\" SET category_key = 'food', category_source = 'rule' WHERE id = ?", (ids[2],))
    u = ap.undo(db, out.run.id)
    assert (u.applied, u.stale) == (out.applied - 2, 2)
    assert categories_of(db)[ids[1]] == ("rent", "manual") and categories_of(db)[ids[2]] == ("food", "rule")
    assert repo.get_run(db, out.run.id).state == "partially_undone"  # type: ignore[union-attr]
    assert ap.conflicts(db, u.run.id) == [ids[1], ids[2]]
    with pytest.raises(svc.RuleError) as e:
        ap.conflicts(db, out.run.id)  # an apply has none
    assert e.value.code == "bad_run_state"


def test_an_apply_is_undone_once(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    out = applied(db)
    ap.undo(db, out.run.id)
    with pytest.raises(svc.RuleError) as e:
        ap.undo(db, out.run.id)
    assert e.value.code == "already_undone"


def test_only_a_stopped_or_finished_apply_is_undone(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    d = svc.new_draft(db)
    p = ap.dry_run(db, d.id)
    running = repo.create_run(db, "apply", d.id, dry_run_id=p.run.id)
    repo.transition(db, running, "running")
    for run_id, code in ((running, "bad_run_state"), (p.run.id, "bad_run_state"), (999, "bad_run_state")):
        with pytest.raises(svc.RuleError) as e:
            ap.undo(db, run_id)
        assert e.value.code == code


def test_an_undo_is_chunked_and_resumable_and_ends_where_an_uninterrupted_one_does(db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ledger(db, tmp_path)
    start = table(db)
    out = applied(db)
    settings.set_many(db, {ap.CHUNK_KEY: 4})
    stop_undo_after(monkeypatch, 1)
    with pytest.raises(svc.RuleError) as e:
        ap.undo(db, out.run.id)
    assert e.value.code == "run_failed"
    stopped = repo.list_runs(db)[0]
    assert (stopped.kind, stopped.state, stopped.rows_seen) == ("undo", "failed", 4)
    assert repo.get_run(db, out.run.id).state == "completed"  # type: ignore[union-attr]  # not undone until the undo is
    assert table(db) != start and active_id(db) == out.run.ruleset_id
    monkeypatch.setattr(repo, "record_chunk", REAL_RECORD)
    with pytest.raises(svc.RuleError) as again:
        ap.undo(db, out.run.id)  # not a second undo: the first one is waiting to be resumed
    assert again.value.code == "undo_unfinished" and str(stopped.id) in str(again.value)
    done = ap.resume(db, stopped.id)
    assert done.run.state == "completed" and done.applied == out.applied
    assert table(db) == start and repo.get_run(db, out.run.id).state == "undone"  # type: ignore[union-attr]
    assert active_id(db) == out.run.from_ruleset_id


def test_a_resumed_undo_still_puts_the_rules_back_only_if_it_was_asked_to(db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ledger(db, tmp_path)
    out = applied(db)
    settings.set_many(db, {ap.CHUNK_KEY: 4})
    stop_undo_after(monkeypatch, 1)
    with pytest.raises(svc.RuleError):
        ap.undo(db, out.run.id, reactivate=False)
    monkeypatch.setattr(repo, "record_chunk", REAL_RECORD)
    ap.resume(db, repo.list_runs(db)[0].id)
    assert active_id(db) == out.run.ruleset_id


def test_a_cancelled_apply_that_changed_some_rows_can_be_undone(db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ledger(db, tmp_path)
    start = table(db)
    settings.set_many(db, {ap.CHUNK_KEY: 4})
    d = svc.new_draft(db)
    d = svc.edit_draft(db, d.id, rs(B), expected_revision=d.revision)
    p = ap.dry_run(db, d.id)
    n = {"c": 0}

    def fail_second(conn: sqlite3.Connection, run_id: int, changes, **kw):  # type: ignore[no-untyped-def]
        n["c"] += 1
        if n["c"] == 2:
            raise RuntimeError("stop")
        return REAL_RECORD(conn, run_id, changes, **kw)

    monkeypatch.setattr(repo, "record_chunk", fail_second)
    with pytest.raises(svc.RuleError):
        ap.apply(db, p.run.id)
    monkeypatch.setattr(repo, "record_chunk", REAL_RECORD)
    half = repo.list_runs(db)[0]
    assert half.state == "failed" and table(db) != start
    u = ap.undo(db, half.id)
    assert table(db) == start and u.run.state == "completed"
    assert repo.get_run(db, half.id).state == "undone"  # type: ignore[union-attr]
    assert active_id(db) == 1


def test_an_undo_of_a_second_apply_does_not_reach_back_into_the_first(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    first = applied(db, B)
    after_first = table(db)
    second = applied(db, C)
    assert table(db) != after_first
    ap.undo(db, second.run.id)
    assert table(db) == after_first
    assert active_id(db) == first.run.ruleset_id


# the change logs are kept for the last runs only


def test_old_change_logs_are_pruned_and_a_pruned_apply_cannot_be_undone(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    first = applied(db, B)
    second = applied(db, C)
    assert repo.count_changes(db, first.run.id) > 0
    removed = ap.prune_logs(db, keep=1)
    assert removed >= 1 and repo.count_changes(db, first.run.id) == 0 and repo.count_changes(db, second.run.id) > 0
    with pytest.raises(svc.RuleError) as e:
        ap.undo(db, first.run.id)
    assert e.value.code == "log_pruned"
    assert repo.get_run(db, first.run.id).state == "completed"  # type: ignore[union-attr]
    assert ap.undo(db, second.run.id).run.state == "completed"


def test_a_finished_run_keeps_the_logs_of_the_last_twenty_runs_only(db: sqlite3.Connection, tmp_path: Path) -> None:
    assert ap.KEEP_RUNS == 20
    ledger(db, tmp_path, per_kind=1)
    runs = [applied(db, B if i % 2 == 0 else C) for i in range(21)]
    assert repo.count_changes(db, runs[0].run.id) == 0 and repo.get_run(db, runs[0].run.id) is not None
    assert all(repo.count_changes(db, r.run.id) > 0 for r in runs[1:])


def test_the_log_a_stopped_apply_needs_is_not_pruned(db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ledger(db, tmp_path)
    settings.set_many(db, {ap.CHUNK_KEY: 4})
    d = svc.new_draft(db)
    d = svc.edit_draft(db, d.id, rs(B), expected_revision=d.revision)
    p = ap.dry_run(db, d.id)
    n = {"c": 0}

    def fail_second(conn: sqlite3.Connection, run_id: int, changes, **kw):  # type: ignore[no-untyped-def]
        n["c"] += 1
        if n["c"] == 2:
            raise RuntimeError("stop")
        return REAL_RECORD(conn, run_id, changes, **kw)

    monkeypatch.setattr(repo, "record_chunk", fail_second)
    with pytest.raises(svc.RuleError):
        ap.apply(db, p.run.id)
    monkeypatch.setattr(repo, "record_chunk", REAL_RECORD)
    db.execute("UPDATE rule_run SET expires_at = '2000-01-01T00:00:00+00:00' WHERE id = ?", (p.run.id,))
    ap.prune_logs(db, keep=20)
    assert repo.count_changes(db, p.run.id) > 0  # the apply that follows it can still be resumed
    stopped = repo.list_runs(db)[0]
    assert ap.resume(db, stopped.id).run.state == "completed"
    ap.prune_logs(db, keep=20)
    assert repo.count_changes(db, p.run.id) == 0  # an expired preview nobody needs any more goes


# recovery


def test_a_run_a_restart_cut_short_is_marked_failed_with_its_cursor_and_can_be_resumed(db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ledger(db, tmp_path)
    settings.set_many(db, {ap.CHUNK_KEY: 4})
    d = svc.new_draft(db)
    d = svc.edit_draft(db, d.id, rs(B), expected_revision=d.revision)
    p = ap.dry_run(db, d.id)

    def die(*a, **kw):  # type: ignore[no-untyped-def]
        raise KeyboardInterrupt  # the process is gone: nothing marks the run failed
    n = {"c": 0}

    def die_second(conn: sqlite3.Connection, run_id: int, changes, **kw):  # type: ignore[no-untyped-def]
        n["c"] += 1
        if n["c"] == 2:
            die()
        return REAL_RECORD(conn, run_id, changes, **kw)

    monkeypatch.setattr(repo, "record_chunk", die_second)
    with pytest.raises(KeyboardInterrupt):
        ap.apply(db, p.run.id)
    monkeypatch.setattr(repo, "record_chunk", REAL_RECORD)
    stuck = repo.list_runs(db)[0]
    assert stuck.state == "running" and repo.active_run(db) is not None  # the slot is held by a dead run
    assert ap.recover(db) == [stuck.id]
    run = repo.get_run(db, stuck.id)
    assert run is not None and run.state == "failed" and run.cursor_txn_id == stuck.cursor_txn_id and run.error is not None
    assert repo.active_run(db) is None
    assert ap.recover(db) == []  # nothing left to recover
    assert ap.resume(db, stuck.id).run.state == "completed"
    assert svc.status(db).in_sync


def test_recovery_fails_a_pending_or_running_preview_and_leaves_finished_runs_alone(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    d = svc.new_draft(db)
    done = ap.dry_run(db, d.id)
    mid = repo.create_run(db, "dry_run", d.id)
    repo.transition(db, mid, "running")
    waiting = repo.create_run(db, "apply", d.id)
    assert ap.recover(db) == [mid, waiting]
    assert [repo.get_run(db, i).state for i in (done.run.id, mid, waiting)] == ["completed", "failed", "failed"]  # type: ignore[union-attr]

