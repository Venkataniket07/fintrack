"""services/rules: drafts, activation and status. All data is invented."""

import sqlite3
from pathlib import Path

import pytest

from app.repo import rules as repo
from app.services import rules as svc
from app.services import rules_apply as ap
from tests.repo.rules_support import B, active_id, ledger, rs


def codes(excinfo: pytest.ExceptionInfo[svc.RuleError]) -> str:
    return excinfo.value.code


def test_a_draft_is_a_copy_of_the_active_ruleset(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    first = repo.active_info(db)
    assert first is not None
    d = svc.new_draft(db, note="try zomato")
    assert (d.state, d.parent_version, d.source, d.note, d.checksum) == ("draft", first.version, "user", "try zomato", first.checksum)
    assert repo.load(db, d.id) == repo.load(db, first.id)
    assert active_id(db) == first.id  # nothing changed for the rows or for imports


def test_a_retired_ruleset_can_be_copied_into_a_draft_to_go_back_to_it(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    v1 = active_id(db)
    d = svc.new_draft(db)
    svc.edit_draft(db, d.id, rs(B), expected_revision=d.revision)
    svc.activate(db, d.id)
    back = svc.new_draft(db, from_id=v1)
    assert repo.load(db, back.id) == repo.load(db, v1) and back.parent_version == 1


def test_there_is_one_draft_at_a_time(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    v1 = active_id(db)
    d = svc.new_draft(db)
    for from_id in (None, v1):
        with pytest.raises(svc.RuleError) as e:
            svc.new_draft(db, from_id=from_id)
        assert codes(e) == "draft_exists" and f"Version {d.version}" in str(e.value)
    assert [i.id for i in repo.list_infos(db) if i.state == "draft"] == [d.id]
    svc.discard_draft(db, d.id)
    again = svc.new_draft(db)  # a discarded draft leaves room for the next
    svc.activate(db, again.id)
    assert svc.new_draft(db).state == "draft"  # so does one that became the active ruleset


def test_a_draft_needs_something_to_copy(db: sqlite3.Connection) -> None:
    with pytest.raises(svc.RuleError) as e:
        svc.new_draft(db)
    assert codes(e) == "no_active_ruleset"
    with pytest.raises(svc.RuleError) as e:
        svc.new_draft(db, from_id=99)
    assert codes(e) == "not_found"


def test_editing_a_draft_replaces_it_and_two_edits_from_one_revision_cannot_both_win(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    d = svc.new_draft(db)
    edited = svc.edit_draft(db, d.id, rs(B), expected_revision=d.revision, note="more places")
    assert (edited.revision, edited.note, edited.checksum) == (d.revision + 1, "more places", rs(B).checksum())
    with pytest.raises(svc.RuleError) as e:
        svc.edit_draft(db, d.id, rs(B), expected_revision=d.revision)
    assert codes(e) == "stale_ruleset"
    assert repo.load(db, d.id) == rs(B)


def test_only_a_draft_is_edited_or_discarded(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    v1 = active_id(db)
    for call in (lambda: svc.edit_draft(db, v1, rs(B), expected_revision=1), lambda: svc.discard_draft(db, v1)):
        with pytest.raises(svc.RuleError) as e:
            call()
        assert codes(e) == "not_a_draft"
    with pytest.raises(svc.RuleError) as e:
        svc.discard_draft(db, 99)
    assert codes(e) == "not_found"


def test_a_ruleset_that_does_not_fit_is_refused_with_where(db: sqlite3.Connection) -> None:
    good = rs(B).model_dump(mode="json")
    assert svc.parse(good) == rs(B)
    bad = {**good, "rules": [{**good["rules"][0], "category": "no_such_category"}]}
    with pytest.raises(svc.RuleError) as e:
        svc.parse(bad)
    assert codes(e) == "invalid_ruleset" and "no_such_category" in str(e.value)
    with pytest.raises(svc.RuleError) as e:
        svc.parse({"categories": []})
    assert codes(e) == "invalid_ruleset"
    with pytest.raises(svc.RuleError):
        svc.parse("not a ruleset")


def test_discarding_a_draft_takes_its_previews_with_it(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    d = svc.new_draft(db)
    svc.edit_draft(db, d.id, rs(B), expected_revision=d.revision)
    preview = ap.dry_run(db, d.id)
    assert repo.count_changes(db, preview.run.id) > 0
    svc.discard_draft(db, d.id)
    assert repo.get_info(db, d.id) is None and repo.get_run(db, preview.run.id) is None


def test_editing_a_draft_drops_the_previews_of_its_old_content(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    d = svc.new_draft(db)
    d = svc.edit_draft(db, d.id, rs(B), expected_revision=d.revision)
    preview = ap.dry_run(db, d.id)
    svc.edit_draft(db, d.id, rs(B.replace("uber", "lyft")), expected_revision=d.revision)
    assert repo.get_run(db, preview.run.id) is None
    with pytest.raises(svc.RuleError) as e:
        ap.apply(db, preview.run.id)
    assert codes(e) == "preview_stale"


def test_activation_changes_what_is_active_and_says_how_many_rows_the_rules_do_not_know(db: sqlite3.Connection, tmp_path: Path) -> None:
    ids = ledger(db, tmp_path)
    db.execute('UPDATE "transaction" SET category_key = ?, category_source = ? WHERE id = ?', ("legacy_only", "rule", ids[0]))
    d = svc.new_draft(db)
    svc.edit_draft(db, d.id, rs(B), expected_revision=d.revision)
    done = svc.activate(db, d.id)
    assert (done.info.state, done.unknown_key_rows) == ("active", 1)
    assert active_id(db) == d.id
    assert repo.get_info(db, 1).state == "retired"  # type: ignore[union-attr]


def test_activation_refuses_what_it_cannot_activate_and_changes_nothing(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    v1 = active_id(db)
    with pytest.raises(svc.RuleError) as e:
        svc.activate(db, v1)
    assert codes(e) == "not_a_draft"
    d = svc.new_draft(db)
    db.execute("UPDATE ruleset_category SET label = 'Tampered' WHERE ruleset_id = ? AND key = 'food'", (d.id,))
    with pytest.raises(svc.RuleError) as e:
        svc.activate(db, d.id)
    assert codes(e) == "invalid_ruleset" and active_id(db) == v1
    with pytest.raises(svc.RuleError) as e:
        svc.activate(db, 99)
    assert codes(e) == "not_found"


def test_the_ruleset_does_not_change_under_a_run(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    d = svc.new_draft(db)
    held = repo.create_run(db, "apply", d.id)  # an apply is pending
    with pytest.raises(svc.RuleError) as e:
        svc.activate(db, d.id)
    assert codes(e) == "run_busy" and repo.get_info(db, d.id).state == "draft"  # type: ignore[union-attr]
    repo.transition(db, held, "cancelled")
    assert svc.activate(db, d.id).info.state == "active"


def test_status_says_which_ruleset_the_rows_were_last_brought_to(db: sqlite3.Connection, tmp_path: Path) -> None:
    ledger(db, tmp_path)
    first = svc.status(db)
    assert first.active is not None and first.applied_id is None and not first.in_sync and first.run is None
    d = svc.new_draft(db)
    d = svc.edit_draft(db, d.id, rs(B), expected_revision=d.revision)
    ap.apply(db, ap.dry_run(db, d.id).run.id)
    now = svc.status(db)
    assert now.active is not None and now.active.id == d.id and now.applied_id == d.id and now.in_sync
    svc.activate(db, svc.new_draft(db).id)  # a copy is active, but the rows were brought to the one before it
    after = svc.status(db)
    assert after.applied_id == d.id and not after.in_sync
