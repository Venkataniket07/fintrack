"""services/rules_apply: dry run, apply, cancel and resume. The oracle for what an apply must leave is the legacy engine
run over the same ledger with the new rules, which the parity corpus already holds the stored engine to. All data is
invented."""

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.repo import rules as repo
from app.repo import settings
from app.repo.db import connect
from app.services import rules as svc
from app.services import rules_apply as ap
from tests.repo.conftest import add_txn
from tests.repo.rules_support import B, C, active_id, categories_of, ledger, rerun, rs, store, table


def draft_of(db: sqlite3.Connection, text: str = B) -> int:
    d = svc.new_draft(db)
    return svc.edit_draft(db, d.id, rs(text), expected_revision=d.revision).id


def expected_after(tmp_path: Path, text: str, mark_manual: tuple[int, ...] = ()) -> list[tuple[object, ...]]:
    """What a plain re-run of the rules leaves on the same ledger once `text` is the rules (the oracle for an apply)."""
    other = connect(str(tmp_path / "oracle.db"))
    try:
        ledger(other, tmp_path / "oracle")
        for i in mark_manual:
            other.execute("UPDATE \"transaction\" SET category_key = 'rent', category_source = 'manual' WHERE id = ?", (i,))
        store(other, text)
        rerun(other)
        return table(other)
    finally:
        other.close()


@pytest.fixture(autouse=True)
def oracle_dir(tmp_path: Path) -> None:
    (tmp_path / "oracle").mkdir()


REAL_RECORD = repo.record_chunk


def break_after(monkeypatch: pytest.MonkeyPatch, chunks: int, error: Exception | None = None) -> list[int]:
    """record_chunk fails once `chunks` chunks have been written. Returns the list of chunk sizes it wrote."""
    seen: list[int] = []

    def wrapper(conn: sqlite3.Connection, run_id: int, changes, **kw):  # type: ignore[no-untyped-def]
        if len(seen) >= chunks:
            raise error or RuntimeError("the disk is on fire")
        seen.append(kw["seen"])
        return REAL_RECORD(conn, run_id, changes, **kw)

    monkeypatch.setattr(repo, "record_chunk", wrapper)
    return seen


# dry run


def test_a_dry_run_lists_what_would_change_and_writes_nothing_to_the_rows(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path, per_kind=4)
    d = draft_of(db)
    before = table(db)
    p = ap.dry_run(db, d)
    assert table(db) == before and repo.active_info(db).id == 1  # type: ignore[union-attr]
    assert (p.run.kind, p.run.state, p.run.ruleset_id, p.run.from_ruleset_id) == ("dry_run", "completed", d, 1)
    assert p.changed == 12 and p.run.rows_seen == 20 and not p.aggregate_only  # zomato, flipkart and uber rows gain a category
    log = repo.changes(db, p.run.id)
    assert len(log) == 12 and all("manual" not in (c.before_source, c.after_source) for c in log)
    assert sorted(p.moves) == [("none", "food", 4), ("none", "shopping", 4), ("none", "transport", 4)]


def test_the_proposals_are_the_rows_the_new_rules_would_move_and_no_others(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path, per_kind=4)
    p = ap.dry_run(db, draft_of(db))
    moved = {c.txn_id: (c.before_key, c.after_key) for c in repo.changes(db, p.run.id)}
    oracle = {r[0]: r[1] for r in expected_after(tmp_path, B)}
    now = {i: k for i, (k, _) in categories_of(db).items()}
    assert moved == {i: (now[i], oracle[i]) for i in now if now[i] != oracle[i]}
    assert p.moves and sum(n for _, _, n in p.moves) == len(moved)


def test_a_manual_row_is_never_proposed_and_is_counted(db: sqlite3.Connection, tmp_path: Path) -> None:
    ids = ledger(db, tmp_path)
    zomato = ids[1]  # a row B would categorise, set by hand to something else
    db.execute("UPDATE \"transaction\" SET category_key = 'rent', category_source = 'manual' WHERE id = ?", (zomato,))
    p = ap.dry_run(db, draft_of(db))
    assert zomato not in {c.txn_id for c in repo.changes(db, p.run.id)}
    assert p.skipped_manual == 1


def test_a_dry_run_expires_and_names_what_it_compared_with(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    p = ap.dry_run(db, draft_of(db))
    assert p.run.expires_at is not None
    left = datetime.fromisoformat(p.run.expires_at) - datetime.now(UTC)
    assert timedelta(minutes=1) < left <= timedelta(seconds=ap.PREVIEW_TTL_SECONDS)
    summary = json.loads(p.run.summary_json or "{}")
    assert summary["checksum"] == rs(B).checksum()


def test_only_a_draft_is_previewed(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    with pytest.raises(svc.RuleError) as e:
        ap.dry_run(db, active_id(db))
    assert e.value.code == "not_a_draft"
    with pytest.raises(svc.RuleError) as e:
        ap.dry_run(db, 99)
    assert e.value.code == "not_found"


def test_a_preview_over_the_cap_keeps_the_counts_and_not_the_rows(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    settings.set_many(db, {ap.CHUNK_KEY: 3})
    d = draft_of(db)
    full = ap.dry_run(db, d)
    p = ap.dry_run(db, d, max_rows=full.changed - 1)
    assert p.aggregate_only and p.changed == full.changed and repo.count_changes(db, p.run.id) == 0
    assert p.run.state == "completed" and p.run.rows_seen == full.run.rows_seen
    assert p.moves == full.moves  # the totals per move are still known


def test_a_dry_run_that_fails_is_marked_failed_and_is_not_applied(db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ledger(db, tmp_path)
    d = draft_of(db)
    settings.set_many(db, {ap.CHUNK_KEY: 5})
    break_after(monkeypatch, 1)
    with pytest.raises(svc.RuleError) as e:
        ap.dry_run(db, d)
    assert e.value.code == "run_failed"
    run = repo.list_runs(db)[0]
    assert (run.kind, run.state, run.error) == ("dry_run", "failed", "RuntimeError")
    monkeypatch.setattr(repo, "record_chunk", REAL_RECORD)
    with pytest.raises(svc.RuleError) as e2:
        ap.apply(db, run.id)
    assert e2.value.code == "bad_run_state"


# apply


def test_an_apply_does_what_the_preview_showed_and_leaves_the_rows_as_the_new_rules_would(db: sqlite3.Connection, tmp_path: Path) -> None:
    ids = ledger(db, tmp_path)
    d = draft_of(db)
    p = ap.dry_run(db, d)
    out = ap.apply(db, p.run.id)
    assert (out.run.kind, out.run.state, out.run.ruleset_id, out.run.from_ruleset_id, out.run.dry_run_id) == ("apply", "completed", d, 1, p.run.id)
    assert (out.applied, out.stale, out.skipped_manual, out.new_rows) == (p.changed, 0, 0, 0)
    assert table(db) == expected_after(tmp_path, B)
    assert active_id(db) == d and svc.status(db).in_sync
    log = {c.txn_id: c for c in repo.changes(db, out.run.id)}
    assert log.keys() == {c.txn_id for c in repo.changes(db, p.run.id)} and len(log) == out.applied
    assert all(c.rule_id is not None for c in log.values() if c.via == "rule")
    assert {c.rule_ref for c in log.values()} == {"food", "shopping", "transport"}  # each change names the rule that decided it
    assert repo.active_run(db) is None and len(ids) == 20


def test_an_apply_touches_no_row_that_was_set_by_hand(db: sqlite3.Connection, tmp_path: Path) -> None:
    ids = ledger(db, tmp_path)
    mine = (ids[1], ids[2])
    for i in mine:
        db.execute("UPDATE \"transaction\" SET category_key = 'rent', category_source = 'manual' WHERE id = ?", (i,))
    p = ap.dry_run(db, draft_of(db))
    out = ap.apply(db, p.run.id)
    assert [categories_of(db)[i] for i in mine] == [("rent", "manual")] * 2
    assert out.skipped_manual == 2
    assert table(db) == expected_after(tmp_path, B, mark_manual=mine)


def test_chunks_of_any_size_end_in_the_same_state(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    settings.set_many(db, {ap.CHUNK_KEY: 3})
    p = ap.dry_run(db, draft_of(db))
    out = ap.apply(db, p.run.id)
    assert out.run.rows_seen == 20 and out.run.cursor_txn_id == max(categories_of(db))
    assert table(db) == expected_after(tmp_path, B)


def test_a_manual_edit_between_preview_and_apply_is_kept_and_counted(db: sqlite3.Connection, tmp_path: Path) -> None:
    ids = ledger(db, tmp_path)
    p = ap.dry_run(db, draft_of(db))
    db.execute("UPDATE \"transaction\" SET category_key = 'rent', category_source = 'manual' WHERE id = ?", (ids[1],))
    out = ap.apply(db, p.run.id)
    assert categories_of(db)[ids[1]] == ("rent", "manual")
    assert out.applied == p.changed - 1 and out.skipped_manual == 1


def test_a_row_that_changed_in_another_way_since_the_preview_is_skipped_as_stale(db: sqlite3.Connection, tmp_path: Path) -> None:
    ids = ledger(db, tmp_path)
    p = ap.dry_run(db, draft_of(db))
    # a rules run (not the user) moved one previewed row, and gave a row the preview left alone a category
    db.execute("UPDATE \"transaction\" SET category_key = 'shopping', category_source = 'rule' WHERE id = ?", (ids[1],))
    db.execute("UPDATE \"transaction\" SET category_key = 'shopping', category_source = 'rule' WHERE id = ?", (ids[0],))
    out = ap.apply(db, p.run.id)
    assert out.stale == 2 and out.applied == p.changed - 1
    assert categories_of(db)[ids[1]] == ("shopping", "rule") and categories_of(db)[ids[0]] == ("shopping", "rule")


def test_rows_imported_after_the_preview_are_not_part_of_the_apply(db: sqlite3.Connection, tmp_path: Path) -> None:
    ids = ledger(db, tmp_path)
    p = ap.dry_run(db, draft_of(db))
    acc = db.execute('SELECT account_id FROM "transaction" LIMIT 1').fetchone()[0]
    new = add_txn(db, acc, narration="UPI-ZOMATO-ZOMATO@OKAXIS-UTIB0000002-428157199999-LATE", date="2026-03-01")
    out = ap.apply(db, p.run.id)
    assert out.new_rows == 1 and categories_of(db)[new] == (None, "none")
    assert out.applied == p.changed and len(ids) == 20


def test_an_expired_preview_is_refused(db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ledger(db, tmp_path)
    d = draft_of(db)
    p = ap.dry_run(db, d)
    later = datetime.now(UTC) + timedelta(seconds=ap.PREVIEW_TTL_SECONDS + 5)
    monkeypatch.setattr(ap, "_now", lambda: later)
    with pytest.raises(svc.RuleError) as e:
        ap.apply(db, p.run.id)
    assert e.value.code == "preview_expired"
    assert repo.get_info(db, d).state == "draft" and active_id(db) == 1  # type: ignore[union-attr]


def test_a_preview_against_another_active_ruleset_is_refused(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    p = ap.dry_run(db, draft_of(db))
    other = repo.create_draft(db, rs(C), source="seed")  # an import makes a draft beside the open one
    svc.activate(db, other.id)
    with pytest.raises(svc.RuleError) as e:
        ap.apply(db, p.run.id)
    assert e.value.code == "preview_stale" and active_id(db) == other.id


def test_a_preview_of_a_draft_that_was_edited_behind_the_service_is_refused(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    d = draft_of(db)
    p = ap.dry_run(db, d)
    db.execute("UPDATE ruleset SET revision = revision + 1 WHERE id = ?", (d,))
    with pytest.raises(svc.RuleError) as e:
        ap.apply(db, p.run.id)
    assert e.value.code == "preview_stale"


def test_a_preview_is_used_once(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    p = ap.dry_run(db, draft_of(db))
    ap.apply(db, p.run.id)
    with pytest.raises(svc.RuleError) as e:
        ap.apply(db, p.run.id)
    assert e.value.code == "preview_stale"


def test_apply_needs_a_finished_preview(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    for run_id in (999, repo.create_run(db, "apply", draft_of(db))):
        with pytest.raises(svc.RuleError) as e:
            ap.apply(db, run_id)
        assert e.value.code in ("preview_stale", "bad_run_state")


def test_two_applies_cannot_run_at_once_and_the_refused_one_changes_nothing(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    d = draft_of(db)
    p = ap.dry_run(db, d)
    other = repo.create_draft(db, rs(C), source="user")
    held = repo.create_run(db, "apply", other.id)  # someone else's apply, pending
    before = table(db)
    with pytest.raises(svc.RuleError) as e:
        ap.apply(db, p.run.id)
    assert e.value.code == "run_busy"
    assert table(db) == before and active_id(db) == 1 and repo.get_info(db, d).state == "draft"  # type: ignore[union-attr]
    repo.transition(db, held, "cancelled")
    assert ap.apply(db, p.run.id).run.state == "completed"


def test_an_apply_that_stops_after_a_chunk_keeps_that_chunk_and_the_log_that_goes_with_it(db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ledger(db, tmp_path)
    settings.set_many(db, {ap.CHUNK_KEY: 4})
    d = draft_of(db)
    p = ap.dry_run(db, d)
    before = categories_of(db)
    seen = break_after(monkeypatch, 2)
    with pytest.raises(svc.RuleError) as e:
        ap.apply(db, p.run.id)
    assert e.value.code == "run_failed" and "Resume" in str(e.value)
    run = repo.list_runs(db)[0]
    assert (run.state, run.error, run.rows_seen) == ("failed", "RuntimeError", sum(seen)) and sum(seen) == 8
    assert repo.active_run(db) is None  # the slot is free, so it can be resumed
    now = categories_of(db)
    logged = {c.txn_id: c for c in repo.changes(db, run.id)}
    for txn_id, (key, source) in now.items():
        if txn_id in logged:  # behind the cursor: on the new rules, exactly as logged
            assert (key, source) == (logged[txn_id].after_key, logged[txn_id].after_source)
        else:  # the chunk that failed rolled back whole, and rows ahead are untouched
            assert (key, source) == before[txn_id]
    assert len(logged) == run.rows_changed and max(logged) <= run.cursor_txn_id  # type: ignore[operator]
    oracle = {r[0]: (r[1], r[2]) for r in expected_after(tmp_path, B)}
    assert all(now[i] in (before[i], oracle[i]) for i in now)  # every row is on one ruleset or the other


def test_resume_gives_the_same_end_state_as_an_uninterrupted_run(db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ledger(db, tmp_path)
    settings.set_many(db, {ap.CHUNK_KEY: 4})
    p = ap.dry_run(db, draft_of(db))
    break_after(monkeypatch, 2)
    with pytest.raises(svc.RuleError):
        ap.apply(db, p.run.id)
    monkeypatch.setattr(repo, "record_chunk", REAL_RECORD)
    failed = repo.list_runs(db)[0]
    out = ap.resume(db, failed.id)
    assert out.run.id == failed.id and out.run.state == "completed" and out.run.error is None
    assert out.run.rows_seen == 20 and out.applied == p.changed
    assert table(db) == expected_after(tmp_path, B)
    assert svc.status(db).in_sync


def test_a_busy_database_is_retried_for_the_chunk(db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ledger(db, tmp_path)
    p = ap.dry_run(db, draft_of(db))
    real = REAL_RECORD
    calls = {"n": 0}

    def flaky(*a, **kw):  # type: ignore[no-untyped-def]
        calls["n"] += 1
        if calls["n"] == 1:
            raise sqlite3.OperationalError("database is locked")
        return real(*a, **kw)

    monkeypatch.setattr(repo, "record_chunk", flaky)
    out = ap.apply(db, p.run.id)
    assert out.run.state == "completed" and calls["n"] > 1
    assert table(db) == expected_after(tmp_path, B)


def test_a_database_that_stays_busy_fails_the_run_instead_of_looping(db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ledger(db, tmp_path)
    p = ap.dry_run(db, draft_of(db))
    break_after(monkeypatch, 0, sqlite3.OperationalError("database is locked"))
    with pytest.raises(svc.RuleError):
        ap.apply(db, p.run.id)
    run = repo.list_runs(db)[0]
    assert run.state == "failed" and run.error is not None and "locked" in run.error and run.rows_seen == 0


def test_a_run_cancelled_between_chunks_stops_and_can_be_resumed(db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ledger(db, tmp_path)
    settings.set_many(db, {ap.CHUNK_KEY: 5})
    p = ap.dry_run(db, draft_of(db))
    real = REAL_RECORD
    n = {"c": 0}

    def then_cancel(conn: sqlite3.Connection, run_id: int, changes, **kw):  # type: ignore[no-untyped-def]
        out = real(conn, run_id, changes, **kw)
        n["c"] += 1
        if n["c"] == 1:
            ap.cancel(conn, run_id)  # another request cancels it after the first chunk
        return out

    monkeypatch.setattr(repo, "record_chunk", then_cancel)
    out = ap.apply(db, p.run.id)
    assert out.run.state == "cancelled" and out.run.rows_seen == 5
    monkeypatch.setattr(repo, "record_chunk", REAL_RECORD)
    done = ap.resume(db, out.run.id)
    assert done.run.state == "completed" and table(db) == expected_after(tmp_path, B)


def test_only_a_stopped_apply_is_resumed(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    p = ap.dry_run(db, draft_of(db))
    done = ap.apply(db, p.run.id)
    for run_id in (done.run.id, p.run.id):  # a finished apply, a preview
        with pytest.raises(svc.RuleError) as e:
            ap.resume(db, run_id)
        assert e.value.code == "bad_run_state"
    with pytest.raises(svc.RuleError) as e:
        ap.resume(db, 999)
    assert e.value.code == "not_found"


def test_a_stopped_apply_is_not_resumed_after_another_ruleset_became_active(db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ledger(db, tmp_path)
    settings.set_many(db, {ap.CHUNK_KEY: 4})
    p = ap.dry_run(db, draft_of(db))
    break_after(monkeypatch, 1)
    with pytest.raises(svc.RuleError):
        ap.apply(db, p.run.id)
    monkeypatch.setattr(repo, "record_chunk", REAL_RECORD)
    stopped = repo.list_runs(db)[0]
    svc.activate(db, svc.new_draft(db).id)
    with pytest.raises(svc.RuleError) as e:
        ap.resume(db, stopped.id)
    assert e.value.code == "ruleset_changed"
    assert repo.get_run(db, stopped.id).state == "failed"  # type: ignore[union-attr]


def test_an_aggregate_only_preview_is_applied_when_the_counts_still_hold(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    settings.set_many(db, {ap.CHUNK_KEY: 3})
    p = ap.dry_run(db, draft_of(db), max_rows=1)
    assert p.aggregate_only
    out = ap.apply(db, p.run.id)
    assert out.run.state == "completed" and out.applied == p.changed and repo.count_changes(db, out.run.id) == out.applied
    assert table(db) == expected_after(tmp_path, B)


def test_an_aggregate_only_preview_is_refused_when_the_counts_drifted(db: sqlite3.Connection, tmp_path: Path) -> None:
    ids = ledger(db, tmp_path)
    d = draft_of(db)
    p = ap.dry_run(db, d, max_rows=1)
    db.execute("UPDATE \"transaction\" SET category_key = 'rent', category_source = 'manual' WHERE id = ?", (ids[1],))
    before = table(db)
    with pytest.raises(svc.RuleError) as e:
        ap.apply(db, p.run.id)
    assert e.value.code == "preview_stale" and table(db) == before and active_id(db) == 1


def test_chunk_size_is_a_setting_with_bounds(db: sqlite3.Connection) -> None:
    assert ap.chunk_size(db) == 1000
    for saved, used in ((250, 250), (0, 1), (-5, 1), (10**9, ap.MAX_CHUNK)):
        settings.set_many(db, {ap.CHUNK_KEY: saved})
        assert ap.chunk_size(db) == used


def test_money_is_untouched_by_a_run(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    money = lambda: db.execute('SELECT id, amount_paise, direction, balance_paise, narration, txn_date FROM "transaction" ORDER BY id').fetchall()  # noqa: E731
    before = money()
    ap.apply(db, ap.dry_run(db, draft_of(db)).run.id)
    assert money() == before


def test_the_log_never_holds_a_narration_an_amount_or_a_name(db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ledger(db, tmp_path)
    p = ap.dry_run(db, draft_of(db))
    break_after(monkeypatch, 0, ValueError("UPI-ZOMATO-ZOMATO@OKAXIS-UTIB0000002 owes 12345"))
    with pytest.raises(svc.RuleError) as e:
        ap.apply(db, p.run.id)
    run = repo.list_runs(db)[0]
    assert run.error == "ValueError" and "ZOMATO" not in str(e.value) and "12345" not in str(e.value)

