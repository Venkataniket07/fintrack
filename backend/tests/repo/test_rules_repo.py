"""repo/rules.py: rulesets stored as snapshots, and the runs and change logs that go with them. Invented data only."""

import sqlite3
from pathlib import Path

import pytest

from app.categorize import parse_categories
from app.repo import rules
from app.repo.db import transaction
from app.repo.rules import Change
from app.rules.legacy import ruleset_from_categories
from app.rules.ruleset import RuleSet
from tests.repo.conftest import add_account, add_txn, count

FROZEN = Path(__file__).resolve().parents[1] / "fixtures" / "rules_parity" / "categories.yaml"


def sample() -> RuleSet:
    return ruleset_from_categories(parse_categories(FROZEN.read_text(encoding="utf-8")))


def tiny(*, rent: int = 20, label: str = "Food") -> RuleSet:
    return RuleSet.model_validate({
        "categories": [{"key": "food", "label": label, "kind": "expense"}, {"key": "rent", "label": "Rent", "kind": "expense"},
                       {"key": "refund", "label": "Refund", "kind": "income"}],
        "rules": [{"ref": "food", "priority": 10, "category": "food", "refund_eligible": True,
                   "when": {"op": "contains_word", "field": "subject", "value": "swiggy"}},
                  {"ref": "rent", "priority": rent, "category": "rent",
                   "when": {"op": "all", "items": [{"op": "equals", "field": "direction", "value": "debit"},
                                                    {"op": "gte", "field": "amount", "value": 1000000}]}}],
        "refund_category": "refund"})


# rulesets


def test_a_snapshot_is_stored_and_read_back_exactly(db: sqlite3.Connection) -> None:
    rs = sample()
    info = rules.create_draft(db, rs, source="seed", source_sha256="b" * 64, note="from the file")
    assert (info.version, info.state, info.revision, info.parent_version) == (1, "draft", 1, None)
    assert (info.source, info.source_sha256, info.note) == ("seed", "b" * 64, "from the file")
    assert info.checksum == rs.checksum()
    assert rules.load(db, info.id) == rs
    assert rules.get_info(db, info.id) == info


def test_all_and_any_survive_storage_and_the_shipped_file_keeps_its_modes(db: sqlite3.Connection) -> None:
    word = lambda v: {"op": "contains_word", "field": "subject", "value": v}  # noqa: E731
    both = {"op": "all", "items": [word("uber"), word("ola")]}
    base = tiny().model_dump(mode="json")
    custom = RuleSet.model_validate({**base, "rules": [
        {**base["rules"][0], "when": both},
        {**base["rules"][1], "when": {"op": "any", "items": [both, word("rapido")]}}]})
    shipped = ruleset_from_categories(parse_categories((Path(__file__).resolve().parents[2] / "categories.yaml").read_text(encoding="utf-8")))
    for rs in (custom, shipped):
        info = rules.create_draft(db, rs, source="seed")
        assert rules.load(db, info.id) == rs
    assert rules.load(db, 1).rules[0].when.op == "all" and rules.load(db, 1).rules[1].when.op == "any"
    by_ref = {r.ref: r.when for r in rules.load(db, 2).rules}
    assert by_ref["credit_card_payment"].op == "any"  # a transfer is on either side: any of its keywords
    assert by_ref["salary"].op == "all" and [i.op for i in by_ref["salary"].items] == ["equals", "any"]  # a credit and one of them


def test_versions_count_up_from_the_highest_one_kept(db: sqlite3.Connection) -> None:
    a = rules.create_draft(db, tiny(), source="user")
    b = rules.create_draft(db, tiny(), source="user", parent_version=a.version)
    assert (a.version, b.version, b.parent_version) == (1, 2, 1)
    rules.discard_draft(db, b.id)
    assert rules.create_draft(db, tiny(), source="user").version == 2  # counted from the highest kept
    assert [i.version for i in rules.list_infos(db)] == [2, 1]  # newest first


def test_a_draft_is_replaced_whole_and_its_revision_counts_the_edits(db: sqlite3.Connection) -> None:
    d = rules.create_draft(db, tiny(), source="user")
    edited = rules.replace_draft(db, d.id, tiny(rent=30, label="Eating out"), expected_revision=1, note="renamed")
    assert (edited.revision, edited.note, edited.checksum) == (2, "renamed", tiny(rent=30, label="Eating out").checksum())
    assert rules.load(db, d.id) == tiny(rent=30, label="Eating out")
    assert count(db, "ruleset_rule") == 2 and count(db, "ruleset_category") == 3  # replaced, not added to


def test_two_edits_from_the_same_revision_cannot_both_win(db: sqlite3.Connection) -> None:
    d = rules.create_draft(db, tiny(), source="user")
    rules.replace_draft(db, d.id, tiny(rent=30), expected_revision=1)
    with pytest.raises(rules.StaleRuleset):
        rules.replace_draft(db, d.id, tiny(rent=40), expected_revision=1)
    assert rules.load(db, d.id) == tiny(rent=30)


def test_only_a_draft_can_be_edited_or_discarded(db: sqlite3.Connection) -> None:
    d = rules.create_draft(db, tiny(), source="user")
    rules.activate(db, d.id)
    with pytest.raises(rules.NotADraft):
        rules.replace_draft(db, d.id, tiny(rent=30), expected_revision=1)
    with pytest.raises(rules.NotADraft):
        rules.discard_draft(db, d.id)
    assert rules.load(db, d.id) == tiny()
    with pytest.raises(rules.RulesetNotFound):
        rules.replace_draft(db, 999, tiny(), expected_revision=1)
    with pytest.raises(rules.RulesetNotFound):
        rules.discard_draft(db, 999)
    assert rules.get_info(db, 999) is None
    with pytest.raises(rules.RulesetNotFound):
        rules.load(db, 999)


def test_a_failed_edit_leaves_the_draft_as_it_was(db: sqlite3.Connection) -> None:
    d = rules.create_draft(db, tiny(), source="user")
    db.execute("CREATE TRIGGER boom BEFORE INSERT ON ruleset_rule BEGIN SELECT RAISE(ABORT, 'boom'); END")
    with pytest.raises(sqlite3.DatabaseError, match="boom"):
        rules.replace_draft(db, d.id, tiny(rent=30), expected_revision=1)
    db.execute("DROP TRIGGER boom")
    info = rules.get_info(db, d.id)
    assert rules.load(db, d.id) == tiny() and info is not None and info.revision == 1


def test_activation_swaps_the_active_snapshot_in_one_step(db: sqlite3.Connection) -> None:
    assert rules.load_active(db) is None and rules.active_info(db) is None
    a = rules.create_draft(db, tiny(), source="user")
    b = rules.create_draft(db, tiny(rent=30), source="user")
    first = rules.activate(db, a.id)
    assert first.state == "active" and first.activated_at is not None and first.retired_at is None
    got = rules.load_active(db)
    assert got is not None and got[0].id == a.id and got[1] == tiny()
    second = rules.activate(db, b.id)
    assert second.state == "active"
    assert rules.get_info(db, a.id).state == "retired" and rules.get_info(db, a.id).retired_at is not None  # type: ignore[union-attr]
    assert [i.id for i in rules.list_infos(db) if i.state == "active"] == [b.id]
    assert rules.active_info(db) == second


def test_only_a_draft_can_be_activated_and_a_retired_one_is_not_brought_back(db: sqlite3.Connection) -> None:
    a = rules.create_draft(db, tiny(), source="user")
    rules.activate(db, a.id)
    with pytest.raises(rules.NotADraft):
        rules.activate(db, a.id)
    b = rules.create_draft(db, tiny(rent=30), source="user")
    rules.activate(db, b.id)
    with pytest.raises(rules.NotADraft):
        rules.activate(db, a.id)  # retired: copy it into a new draft instead
    with pytest.raises(rules.RulesetNotFound):
        rules.activate(db, 999)


def test_a_snapshot_that_does_not_hold_together_is_refused_and_the_active_one_stays(db: sqlite3.Connection) -> None:
    a = rules.create_draft(db, tiny(), source="user")
    rules.activate(db, a.id)
    bad = rules.create_draft(db, tiny(rent=30), source="user")
    deep = '{"op":"not","item":' * 20 + '{"op":"equals","field":"direction","value":"debit"}' + "}" * 20
    db.execute("UPDATE ruleset_rule SET when_json = ? WHERE ruleset_id = ? AND ref = 'rent'", (deep, bad.id))
    with pytest.raises(rules.InvalidRuleset, match="rent|deep"):
        rules.activate(db, bad.id)
    assert rules.active_info(db).id == a.id and rules.get_info(db, bad.id).state == "draft"  # type: ignore[union-attr]
    with pytest.raises(rules.InvalidRuleset):
        rules.load(db, bad.id)


def test_a_snapshot_changed_behind_the_repo_is_refused_at_activation(db: sqlite3.Connection) -> None:
    d = rules.create_draft(db, tiny(), source="user")
    db.execute("UPDATE ruleset_category SET label = 'Changed' WHERE ruleset_id = ? AND key = 'food'", (d.id,))
    with pytest.raises(rules.InvalidRuleset, match="checksum"):
        rules.activate(db, d.id)


def test_rule_ids_map_a_ref_to_this_snapshots_copy_of_it(db: sqlite3.Connection) -> None:
    a = rules.create_draft(db, tiny(), source="user")
    b = rules.create_draft(db, tiny(), source="user")
    ids_a, ids_b = rules.rule_ids(db, a.id), rules.rule_ids(db, b.id)
    assert set(ids_a) == set(ids_b) == {"food", "rent"} and not set(ids_a.values()) & set(ids_b.values())


def test_a_ruleset_a_run_used_is_kept(db: sqlite3.Connection) -> None:
    a = rules.create_draft(db, tiny(), source="user")
    rules.create_run(db, "dry_run", a.id)
    with pytest.raises(rules.InUse):
        rules.delete_ruleset(db, a.id)
    gone = rules.create_draft(db, tiny(), source="user")
    rules.delete_ruleset(db, gone.id)
    assert rules.get_info(db, gone.id) is None and count(db, "ruleset_rule") == 2


def test_the_active_ruleset_is_not_deleted(db: sqlite3.Connection) -> None:
    a = rules.create_draft(db, tiny(), source="user")
    rules.activate(db, a.id)
    with pytest.raises(rules.InUse):
        rules.delete_ruleset(db, a.id)


def test_a_snapshot_written_inside_a_failing_transaction_is_not_kept(db: sqlite3.Connection) -> None:
    with pytest.raises(RuntimeError):
        with transaction(db):
            rules.create_draft(db, tiny(), source="user")
            raise RuntimeError
    assert count(db, "ruleset") == count(db, "ruleset_rule") == 0


# runs


def two_rows(db: sqlite3.Connection) -> tuple[int, int, int]:
    account = add_account(db)
    return add_txn(db, account), add_txn(db, account, date="2026-01-06"), add_txn(db, account, date="2026-01-07")


def change(txn: int, rule_id: int | None = None, **kw: object) -> Change:
    base: dict[str, object] = {"txn_id": txn, "before_key": None, "before_source": "none", "after_key": "food",
                               "after_source": "rule", "rule_id": rule_id, "via": "rule" if rule_id else "refund"}
    return Change(**{**base, **kw})  # type: ignore[arg-type]


@pytest.fixture
def rs_id(db: sqlite3.Connection) -> int:
    return rules.create_draft(db, tiny(), source="user").id


def test_a_run_starts_pending_and_takes_the_slot(db: sqlite3.Connection, rs_id: int) -> None:
    rid = rules.create_run(db, "apply", rs_id, from_ruleset_id=rs_id)
    run = rules.get_run(db, rid)
    assert run is not None
    assert (run.kind, run.state, run.ruleset_id, run.from_ruleset_id, run.cursor_txn_id) == ("apply", "pending", rs_id, rs_id, None)
    assert (run.rows_seen, run.rows_changed, run.skipped_manual, run.stale) == (0, 0, 0, 0)
    assert run.started_at is None and run.finished_at is None
    assert rules.active_run(db) == run
    with pytest.raises(rules.RunBusy):
        rules.create_run(db, "apply", rs_id)


def test_a_preview_does_not_take_the_slot_and_may_expire(db: sqlite3.Connection, rs_id: int) -> None:
    rules.create_run(db, "apply", rs_id)
    preview = rules.create_run(db, "dry_run", rs_id, expires_at="2026-01-01T01:00:00+00:00", aggregate_only=True)
    run = rules.get_run(db, preview)
    assert run is not None and run.expires_at == "2026-01-01T01:00:00+00:00" and run.aggregate_only


def test_a_run_names_what_it_follows_or_undoes(db: sqlite3.Connection, rs_id: int) -> None:
    preview = rules.create_run(db, "dry_run", rs_id)
    rules.transition(db, preview, "running")
    rules.transition(db, preview, "completed")
    applied = rules.create_run(db, "apply", rs_id, dry_run_id=preview)
    assert rules.get_run(db, applied).dry_run_id == preview  # type: ignore[union-attr]
    for state in ("running", "completed"):
        rules.transition(db, applied, state)
    undo = rules.create_run(db, "undo", rs_id, undoes_run_id=applied)
    assert rules.get_run(db, undo).undoes_run_id == applied  # type: ignore[union-attr]
    with pytest.raises(ValueError):
        rules.create_run(db, "undo", rs_id)
    with pytest.raises(ValueError):
        rules.create_run(db, "dry_run", rs_id, dry_run_id=preview)
    with pytest.raises(ValueError):
        rules.create_run(db, "nonsense", rs_id)


def test_the_life_of_a_run(db: sqlite3.Connection, rs_id: int) -> None:
    rid = rules.create_run(db, "apply", rs_id)
    running = rules.transition(db, rid, "running")
    assert running.state == "running" and running.started_at is not None and running.finished_at is None
    done = rules.transition(db, rid, "completed")
    assert done.state == "completed" and done.finished_at is not None
    assert rules.active_run(db) is None  # the slot is free again
    assert rules.transition(db, rid, "undone").state == "undone"


def test_a_transition_the_machine_does_not_allow_is_refused(db: sqlite3.Connection, rs_id: int) -> None:
    rid = rules.create_run(db, "apply", rs_id)
    for bad in ("completed", "undone", "pending", "partially_undone"):
        with pytest.raises(rules.BadRunState):
            rules.transition(db, rid, bad)
    rules.transition(db, rid, "running")
    rules.transition(db, rid, "completed")
    for bad in ("running", "failed", "cancelled", "pending"):
        with pytest.raises(rules.BadRunState):
            rules.transition(db, rid, bad)
    with pytest.raises(rules.BadRunState):
        rules.transition(db, 999, "running")
    with pytest.raises(rules.BadRunState):
        rules.transition(db, rid, "bogus")
    preview = rules.create_run(db, "dry_run", rs_id)
    rules.transition(db, preview, "running")
    rules.transition(db, preview, "completed")
    with pytest.raises(rules.BadRunState):
        rules.transition(db, preview, "undone")  # only an apply is undone


def test_a_failed_run_keeps_its_error_and_can_be_resumed(db: sqlite3.Connection, rs_id: int) -> None:
    rid = rules.create_run(db, "apply", rs_id)
    rules.transition(db, rid, "running")
    failed = rules.transition(db, rid, "failed", error="database busy")
    assert (failed.state, failed.error) == ("failed", "database busy") and failed.finished_at is not None
    assert rules.active_run(db) is None
    again = rules.transition(db, rid, "running")  # resume
    assert (again.state, again.error, again.finished_at) == ("running", None, None)
    assert rules.active_run(db).id == rid  # type: ignore[union-attr]


def test_a_failed_run_cannot_be_resumed_while_another_holds_the_slot(db: sqlite3.Connection, rs_id: int) -> None:
    first = rules.create_run(db, "apply", rs_id)
    rules.transition(db, first, "running")
    rules.transition(db, first, "cancelled")
    second = rules.create_run(db, "apply", rs_id)
    with pytest.raises(rules.RunBusy):
        rules.transition(db, first, "running")
    assert rules.get_run(db, first).state == "cancelled" and rules.active_run(db).id == second  # type: ignore[union-attr]


def test_a_chunk_writes_its_changes_and_the_cursor_together(db: sqlite3.Connection, rs_id: int) -> None:
    a, b, c = two_rows(db)
    rule_id = rules.rule_ids(db, rs_id)["food"]
    rid = rules.create_run(db, "apply", rs_id)
    rules.transition(db, rid, "running")
    run = rules.record_chunk(db, rid, [change(a, rule_id), change(b)], cursor_txn_id=b, seen=2, skipped_manual=1)
    assert (run.cursor_txn_id, run.rows_seen, run.rows_changed, run.skipped_manual, run.stale) == (b, 2, 2, 1, 0)
    run = rules.record_chunk(db, rid, [change(c, rule_id)], cursor_txn_id=c, seen=5, stale=2)
    assert (run.cursor_txn_id, run.rows_seen, run.rows_changed, run.skipped_manual, run.stale) == (c, 7, 3, 1, 2)
    assert rules.changes(db, rid) == [change(a, rule_id, rule_ref="food"), change(b), change(c, rule_id, rule_ref="food")]
    assert rules.count_changes(db, rid) == 3


def test_a_chunk_that_fails_leaves_neither_changes_nor_cursor(db: sqlite3.Connection, rs_id: int) -> None:
    a, b, _ = two_rows(db)
    rid = rules.create_run(db, "apply", rs_id)
    rules.transition(db, rid, "running")
    rules.record_chunk(db, rid, [change(a)], cursor_txn_id=a, seen=1)
    with pytest.raises(sqlite3.IntegrityError):
        rules.record_chunk(db, rid, [change(b), change(b + 1000)], cursor_txn_id=b, seen=2)  # the second row is not there
    run = rules.get_run(db, rid)
    assert run is not None and (run.cursor_txn_id, run.rows_seen, run.rows_changed) == (a, 1, 1)
    assert [c.txn_id for c in rules.changes(db, rid)] == [a]
    assert not db.in_transaction


def test_a_chunk_is_only_written_to_a_running_run_and_never_moves_the_cursor_back(db: sqlite3.Connection, rs_id: int) -> None:
    a, b, _ = two_rows(db)
    rid = rules.create_run(db, "apply", rs_id)
    with pytest.raises(rules.BadRunState):
        rules.record_chunk(db, rid, [change(a)], cursor_txn_id=a, seen=1)  # still pending
    rules.transition(db, rid, "running")
    rules.record_chunk(db, rid, [change(b)], cursor_txn_id=b, seen=1)
    with pytest.raises(rules.BadRunState):
        rules.record_chunk(db, rid, [change(a)], cursor_txn_id=a, seen=1)
    assert rules.count_changes(db, rid) == 1
    rules.record_chunk(db, rid, [], cursor_txn_id=b, seen=3)  # a chunk that changed nothing still moves the counts
    assert rules.get_run(db, rid).rows_seen == 4  # type: ignore[union-attr]


def test_an_aggregate_only_chunk_counts_changes_it_did_not_keep(db: sqlite3.Connection, rs_id: int) -> None:
    rid = rules.create_run(db, "dry_run", rs_id, aggregate_only=True)
    rules.transition(db, rid, "running")
    run = rules.record_chunk(db, rid, [], cursor_txn_id=500, seen=500, changed=120)
    assert (run.rows_seen, run.rows_changed) == (500, 120) and rules.count_changes(db, rid) == 0


def test_changes_are_read_in_pages_by_row_id(db: sqlite3.Connection, rs_id: int) -> None:
    ids = two_rows(db)
    rid = rules.create_run(db, "apply", rs_id)
    rules.transition(db, rid, "running")
    rules.record_chunk(db, rid, [change(t) for t in reversed(ids)], cursor_txn_id=max(ids), seen=3)
    first = rules.changes(db, rid, limit=2)
    assert [c.txn_id for c in first] == list(ids[:2])
    assert [c.txn_id for c in rules.changes(db, rid, after_txn_id=first[-1].txn_id, limit=2)] == [ids[2]]
    assert rules.changes(db, rid, after_txn_id=ids[2]) == []


def test_a_change_log_can_be_pruned_and_the_run_stays(db: sqlite3.Connection, rs_id: int) -> None:
    a, b, _ = two_rows(db)
    rid = rules.create_run(db, "apply", rs_id)
    rules.transition(db, rid, "running")
    rules.record_chunk(db, rid, [change(a), change(b)], cursor_txn_id=b, seen=2)
    rules.transition(db, rid, "completed")
    assert rules.delete_changes(db, rid) == 2
    assert rules.count_changes(db, rid) == 0 and rules.get_run(db, rid).rows_changed == 2  # type: ignore[union-attr]


def test_runs_are_listed_newest_first_and_a_limit_applies(db: sqlite3.Connection, rs_id: int) -> None:
    ids = []
    for _ in range(3):
        ids.append(rules.create_run(db, "dry_run", rs_id))
    assert [r.id for r in rules.list_runs(db)] == ids[::-1]
    assert [r.id for r in rules.list_runs(db, limit=2)] == ids[:0:-1]
    assert rules.get_run(db, 999) is None


def test_the_summary_of_a_run_is_kept_as_text(db: sqlite3.Connection, rs_id: int) -> None:
    rid = rules.create_run(db, "dry_run", rs_id)
    rules.transition(db, rid, "running")
    done = rules.transition(db, rid, "completed", summary_json='{"food": 3}')
    assert done.summary_json == '{"food": 3}'


# the whole thing travels with the rest


def test_erasing_all_rows_empties_the_new_tables_too(db: sqlite3.Connection, rs_id: int) -> None:
    from app.repo import erase
    a, *_ = two_rows(db)
    rid = rules.create_run(db, "apply", rs_id)
    rules.transition(db, rid, "running")
    rules.record_chunk(db, rid, [change(a)], cursor_txn_id=a, seen=1)
    erase.erase_all_rows(db)
    assert all(count(db, t) == 0 for t in ("ruleset", "ruleset_category", "ruleset_rule", "rule_run", "rule_run_change"))


# a run's lifecycle beyond the first apply: undoing, recovery, previews that are dropped


def test_a_ruleset_can_be_put_back_after_it_was_retired(db: sqlite3.Connection) -> None:
    a = rules.create_draft(db, tiny(), source="user")
    b = rules.create_draft(db, tiny(rent=30), source="user")
    rules.activate(db, a.id)
    rules.activate(db, b.id)
    back = rules.reactivate(db, a.id)
    assert (back.state, back.retired_at) == ("active", None) and back.activated_at is not None
    assert rules.get_info(db, b.id).state == "retired"  # type: ignore[union-attr]
    assert [i.id for i in rules.list_infos(db) if i.state == "active"] == [a.id]
    assert rules.load(db, a.id) == tiny()  # the snapshot itself did not change


def test_only_a_retired_ruleset_is_reactivated(db: sqlite3.Connection) -> None:
    a = rules.create_draft(db, tiny(), source="user")
    with pytest.raises(rules.NotRetired):
        rules.reactivate(db, a.id)  # a draft is activated, not reactivated
    rules.activate(db, a.id)
    with pytest.raises(rules.NotRetired):
        rules.reactivate(db, a.id)
    with pytest.raises(rules.RulesetNotFound):
        rules.reactivate(db, 999)
    assert rules.active_info(db).id == a.id  # type: ignore[union-attr]


def test_a_failed_or_cancelled_apply_can_still_be_undone(db: sqlite3.Connection, rs_id: int) -> None:
    for stop, end in (("failed", "undone"), ("cancelled", "partially_undone")):
        rid = rules.create_run(db, "apply", rs_id)
        rules.transition(db, rid, "running")
        rules.transition(db, rid, stop)
        assert rules.transition(db, rid, end).state == end
        assert rules.active_run(db) is None
    preview = rules.create_run(db, "dry_run", rs_id)
    rules.transition(db, preview, "running")
    rules.transition(db, preview, "failed")
    with pytest.raises(rules.BadRunState):
        rules.transition(db, preview, "undone")  # only an apply is undone


def test_runs_left_unfinished_are_listed(db: sqlite3.Connection, rs_id: int) -> None:
    a = rules.create_run(db, "apply", rs_id)
    p = rules.create_run(db, "dry_run", rs_id)
    rules.transition(db, p, "running")
    done = rules.create_run(db, "dry_run", rs_id)
    rules.transition(db, done, "running")
    rules.transition(db, done, "completed")
    assert [r.id for r in rules.unfinished_runs(db)] == [a, p]


def test_a_preview_is_deleted_with_its_proposals_unless_an_apply_follows_it(db: sqlite3.Connection, rs_id: int) -> None:
    a, b, _ = two_rows(db)
    p = rules.create_run(db, "dry_run", rs_id)
    rules.transition(db, p, "running")
    rules.record_chunk(db, p, [change(a), change(b)], cursor_txn_id=b, seen=2)
    rules.transition(db, p, "completed")
    q = rules.create_run(db, "dry_run", rs_id)
    rules.transition(db, q, "running")
    rules.transition(db, q, "completed")
    applied = rules.create_run(db, "apply", rs_id, dry_run_id=q)
    rules.delete_run(db, p)
    assert rules.get_run(db, p) is None and rules.count_changes(db, p) == 0
    with pytest.raises(rules.InUse):
        rules.delete_run(db, q)
    with pytest.raises(rules.BadRunState):
        rules.delete_run(db, 999)
    with pytest.raises(rules.BadRunState):
        rules.delete_run(db, applied)  # only a preview is deleted


def test_a_preview_turns_aggregate_only_and_drops_what_it_kept(db: sqlite3.Connection, rs_id: int) -> None:
    a, b, _ = two_rows(db)
    p = rules.create_run(db, "dry_run", rs_id)
    with pytest.raises(rules.BadRunState):
        rules.make_aggregate_only(db, p)  # not running yet
    rules.transition(db, p, "running")
    rules.record_chunk(db, p, [change(a)], cursor_txn_id=a, seen=1)
    run = rules.make_aggregate_only(db, p)
    assert run.aggregate_only and rules.count_changes(db, p) == 0 and run.rows_changed == 1  # the count stays
    rules.record_chunk(db, p, [], cursor_txn_id=b, seen=1, changed=2)
    assert rules.get_run(db, p).rows_changed == 3  # type: ignore[union-attr]
    ap = rules.create_run(db, "apply", rs_id)
    rules.transition(db, ap, "running")
    with pytest.raises(rules.BadRunState):
        rules.make_aggregate_only(db, ap)


def test_the_undos_of_a_run_are_found_newest_first(db: sqlite3.Connection, rs_id: int) -> None:
    ap = rules.create_run(db, "apply", rs_id)
    rules.transition(db, ap, "running")
    rules.transition(db, ap, "completed")
    u1 = rules.create_run(db, "undo", rs_id, undoes_run_id=ap)
    rules.transition(db, u1, "running")
    rules.transition(db, u1, "cancelled")
    u2 = rules.create_run(db, "undo", rs_id, undoes_run_id=ap)
    assert [r.id for r in rules.undo_runs_of(db, ap)] == [u2, u1]
    assert rules.undo_runs_of(db, 999) == []


def test_rows_in_one_log_and_not_in_another_are_listed(db: sqlite3.Connection, rs_id: int) -> None:
    a, b, c = two_rows(db)
    one = rules.create_run(db, "dry_run", rs_id)
    two = rules.create_run(db, "dry_run", rs_id)
    for run, rows in ((one, (a, b, c)), (two, (b,))):
        rules.transition(db, run, "running")
        rules.record_chunk(db, run, [change(r) for r in rows], cursor_txn_id=max(rows), seen=len(rows))
    assert rules.unmatched_changes(db, one, two) == [a, c]
    assert rules.unmatched_changes(db, one, two, limit=1) == [a]
    assert rules.unmatched_changes(db, two, one) == []
