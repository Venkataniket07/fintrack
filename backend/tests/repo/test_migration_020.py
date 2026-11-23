"""Migration 020: the ruleset and rule-run tables. It adds tables only, on a database with rows and on an empty one,
and the tables refuse what the rules engine must never store. All data is invented."""

import shutil
import sqlite3
from pathlib import Path

import pytest

from app.repo.db import MIGRATIONS, connect, transaction
from tests.repo.conftest import NOW, add_account, add_txn, count, insert

TABLES = {"ruleset", "ruleset_category", "ruleset_rule", "rule_run", "rule_run_change"}
SHA = "a" * 64


def old_copy(tmp_path: Path) -> Path:
    """The migrations folder as it was before 020."""
    folder = tmp_path / "before"
    folder.mkdir()
    for p in MIGRATIONS.glob("*.sql"):
        if int(p.name[:3]) < 20:
            shutil.copy(p, folder / p.name)
    return folder


def test_a_database_with_rows_keeps_them_and_gains_the_tables(tmp_path: Path) -> None:
    path = str(tmp_path / "old.db")
    conn = connect(path, migrations_dir=old_copy(tmp_path))
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 19
    account = add_account(conn)
    add_txn(conn, account, narration="UPI-KEPT")
    conn.execute('UPDATE "transaction" SET category_key = ?, category_source = ?', ("food", "manual"))
    before = conn.execute('SELECT * FROM "transaction"').fetchall()
    conn.close()

    conn = connect(path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] >= 20
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert TABLES <= names
    assert conn.execute('SELECT * FROM "transaction"').fetchall() == before
    assert all(count(conn, t) == 0 for t in TABLES)  # nothing is imported by the migration
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert list((tmp_path / "backups").glob("old.before-v20.*.db"))  # the copy taken before it ran
    conn.close()


def test_an_empty_database_has_the_tables(db: sqlite3.Connection) -> None:
    names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert TABLES <= names


# the tables refuse what must never be stored


def ruleset(db: sqlite3.Connection, version: int, state: str = "draft", **kw: object) -> int:
    cols: dict[str, object] = {"version": version, "state": state, "source": "user", "checksum": SHA, "created_at": NOW,
                               "activated_at": None if state == "draft" else NOW,
                               "retired_at": NOW if state == "retired" else None, **kw}
    return insert(db, f"INSERT INTO ruleset ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", tuple(cols.values()))


def category(db: sqlite3.Connection, rs: int, key: str = "food", position: int = 0, **kw: object) -> None:
    cols: dict[str, object] = {"ruleset_id": rs, "key": key, "label": key.title(), "kind": "expense",
                               "position": position, **kw}
    db.execute(f"INSERT INTO ruleset_category ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", tuple(cols.values()))


def rule(db: sqlite3.Connection, rs: int, ref: str = "r", priority: int = 10, key: str = "food",
         when: str = '{"op":"all","items":[]}', **kw: object) -> int:
    cols: dict[str, object] = {"ruleset_id": rs, "ref": ref, "priority": priority, "category_key": key,
                               "when_json": when, **kw}
    return insert(db, f"INSERT INTO ruleset_rule ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                  tuple(cols.values()))


def run(db: sqlite3.Connection, rs: int, kind: str = "apply", state: str = "pending", **kw: object) -> int:
    slot = 1 if kind != "dry_run" and state in ("pending", "running") else None
    cols: dict[str, object] = {"kind": kind, "state": state, "ruleset_id": rs, "created_at": NOW, "active_slot": slot, **kw}
    return insert(db, f"INSERT INTO rule_run ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", tuple(cols.values()))


def refused(db: sqlite3.Connection, fn: object, *args: object, **kw: object) -> None:
    assert callable(fn)
    with pytest.raises(sqlite3.IntegrityError):
        fn(db, *args, **kw)


def test_one_active_ruleset_and_a_version_is_used_once(db: sqlite3.Connection) -> None:
    ruleset(db, 1, "active")
    ruleset(db, 2, "retired")
    ruleset(db, 3, "draft")
    ruleset(db, 4, "draft")  # drafts may be many
    refused(db, ruleset, 5, "active")
    refused(db, ruleset, 3, "draft")


@pytest.mark.parametrize("kw", [{"state": "pending"}, {"source": "robot"}, {"checksum": "short"}, {"version": 0},
                                {"parent_version": 5}, {"parent_version": 2}, {"revision": 0},
                                {"source_sha256": "short"}, {"source_sha256": SHA, "source": "user"},
                                {"state": "draft", "activated_at": NOW}, {"state": "active", "activated_at": None},
                                {"state": "retired", "retired_at": None}, {"created_at": "yesterday"}])
def test_a_ruleset_row_must_make_sense(db: sqlite3.Connection, kw: dict[str, object]) -> None:
    base: dict[str, object] = {"version": 2, "state": "draft"}
    refused(db, lambda d, **k: ruleset(d, **k), **{**base, **kw})


def test_the_refund_category_must_be_a_category_of_the_same_snapshot(db: sqlite3.Connection) -> None:
    with transaction(db):  # written in any order, checked when the transaction ends
        a = ruleset(db, 1, refund_category="refund")
        category(db, a, "refund", kind="income")
    with pytest.raises(sqlite3.IntegrityError):
        with transaction(db):
            ruleset(db, 2, refund_category="refund")  # this snapshot has no such category
    assert not db.in_transaction and count(db, "ruleset") == 1


@pytest.mark.parametrize("kw", [{"key": "Food"}, {"key": "1food"}, {"key": "fo od"}, {"key": ""}, {"key": "food-x"},
                                {"label": "  "}, {"kind": "weird"}, {"exclude_from_spend": 2}, {"position": -1}])
def test_a_category_row_must_make_sense(db: sqlite3.Connection, kw: dict[str, object]) -> None:
    rs = ruleset(db, 1)
    refused(db, lambda d, **k: category(d, rs, **k), **kw)


def test_a_category_key_and_position_are_unique_in_a_snapshot(db: sqlite3.Connection) -> None:
    a, b = ruleset(db, 1), ruleset(db, 2)
    category(db, a, "food", 0)
    category(db, b, "food", 0)  # another snapshot may reuse both
    refused(db, lambda d: category(d, a, "food", 1))
    refused(db, lambda d: category(d, a, "rent", 0))


def test_a_snapshot_goes_with_its_categories_and_rules(db: sqlite3.Connection) -> None:
    rs = ruleset(db, 1)
    category(db, rs)
    rule(db, rs)
    db.execute("DELETE FROM ruleset WHERE id = ?", (rs,))
    assert count(db, "ruleset_category") == count(db, "ruleset_rule") == 0


@pytest.mark.parametrize("kw", [{"priority": 0}, {"priority": 1_000_001}, {"ref": ""}, {"ref": "x" * 65},
                                {"when_json": "not json"}, {"when_json": "[1]"}, {"when_json": '"text"'},
                                {"refund_eligible": 2}])
def test_a_rule_row_must_make_sense(db: sqlite3.Connection, kw: dict[str, object]) -> None:
    rs = ruleset(db, 1)
    category(db, rs)
    refused(db, lambda d, **k: rule(d, rs, **k), **kw)


def test_a_rule_ref_and_priority_are_unique_in_a_snapshot(db: sqlite3.Connection) -> None:
    a, b = ruleset(db, 1), ruleset(db, 2)
    for rs in (a, b):
        category(db, rs)
    rule(db, a, "r", 10)
    rule(db, b, "r", 10)
    refused(db, lambda d: rule(d, a, "r", 20))
    refused(db, lambda d: rule(d, a, "s", 10))


def test_a_rule_needs_a_category_of_its_own_snapshot(db: sqlite3.Connection) -> None:
    with transaction(db):
        a = ruleset(db, 1)
        rule(db, a, "r", 10, "food")
        category(db, a, "food")
    with pytest.raises(sqlite3.IntegrityError):
        with transaction(db):
            b = ruleset(db, 2)
            category(db, b, "rent")
            rule(db, b, "r", 10, "food")  # 'food' is in the other snapshot
    assert not db.in_transaction and count(db, "ruleset_rule") == 1


def test_only_one_apply_or_undo_is_pending_or_running(db: sqlite3.Connection) -> None:
    rs = ruleset(db, 1)
    first = run(db, rs, "apply", "running")
    refused(db, run, rs, "apply", "pending")
    refused(db, run, rs, "undo", "pending", undoes_run_id=first)
    run(db, rs, "dry_run", "running")  # a preview is not an apply
    run(db, rs, "dry_run", "pending")
    run(db, rs, "apply", "completed")
    run(db, rs, "apply", "failed")
    db.execute("UPDATE rule_run SET state = 'completed', active_slot = NULL WHERE id = ?", (first,))
    run(db, rs, "apply", "pending")


@pytest.mark.parametrize("kw", [{"kind": "other"}, {"state": "paused"}, {"kind": "undo"},  # an undo names its run
                                {"kind": "dry_run", "dry_run_id": 1}, {"expires_at": NOW},  # only an apply follows a preview
                                {"state": "undone", "kind": "undo", "undoes_run_id": 1},
                                {"active_slot": 2}, {"cursor_txn_id": -1}, {"rows_seen": -1}, {"stale": -1},
                                {"summary_json": "{"}, {"aggregate_only": 2}, {"created_at": "now"}])
def test_a_run_row_must_make_sense(db: sqlite3.Connection, kw: dict[str, object]) -> None:
    rs = ruleset(db, 1)
    run(db, rs, "apply", "completed")
    args: dict[str, object] = {"kind": "apply", "state": "completed", **kw}
    refused(db, lambda d, **k: run(d, rs, **k), **args)


def test_the_slot_is_held_exactly_while_an_apply_or_undo_is_pending_or_running(db: sqlite3.Connection) -> None:
    rs = ruleset(db, 1)
    refused(db, lambda d: d.execute("INSERT INTO rule_run (kind, state, ruleset_id, created_at) VALUES ('apply', 'running', ?, ?)",
                                    (rs, NOW)))  # running without the slot
    refused(db, lambda d: run(d, rs, "apply", "completed", active_slot=1))
    refused(db, lambda d: run(d, rs, "dry_run", "running", active_slot=1))


def test_a_ruleset_a_run_used_cannot_be_deleted(db: sqlite3.Connection) -> None:
    rs = ruleset(db, 1)
    run(db, rs, "apply", "completed")
    refused(db, lambda d: d.execute("DELETE FROM ruleset WHERE id = ?", (rs,)))


def change(db: sqlite3.Connection, r: int, txn: int, **kw: object) -> None:
    cols: dict[str, object] = {"run_id": r, "txn_id": txn, "before_key": None, "before_source": "none",
                               "after_key": "food", "after_source": "rule", "via": "rule", **kw}
    db.execute(f"INSERT INTO rule_run_change ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", tuple(cols.values()))


@pytest.mark.parametrize("kw", [{"before_source": "manual", "before_key": "x"},  # a manual row is never changed
                                {"before_source": "rule"},  # a source with no key
                                {"before_key": "x"}, {"after_source": "none"}, {"after_key": None},
                                {"before_key": "food", "before_source": "rule"},  # a change that changes nothing
                                {"via": "magic"}, {"via": "confirmed_transfer", "rule_id": 1}, {"via": "none", "rule_id": 1}])
def test_a_change_row_must_make_sense(db: sqlite3.Connection, kw: dict[str, object]) -> None:
    rs = ruleset(db, 1)
    r = run(db, rs, "apply", "running")
    txn = add_txn(db, add_account(db))
    refused(db, lambda d, **k: change(d, r, txn, **k), **kw)


def test_a_change_logs_one_row_once_per_run_and_goes_with_its_run_or_row(db: sqlite3.Connection) -> None:
    rs = ruleset(db, 1)
    r = run(db, rs, "apply", "running")
    account = add_account(db)
    a, b = add_txn(db, account), add_txn(db, account, date="2026-01-06")
    change(db, r, a)
    change(db, r, b, before_key="rent", before_source="rule")
    refused(db, lambda d: change(d, r, a))
    db.execute('DELETE FROM "transaction" WHERE id = ?', (a,))
    assert count(db, "rule_run_change") == 1
    db.execute("DELETE FROM rule_run WHERE id = ?", (r,))
    assert count(db, "rule_run_change") == 0


def test_a_change_can_name_the_rule_that_decided_it_and_that_rule_is_kept(db: sqlite3.Connection) -> None:
    rs = ruleset(db, 1)
    category(db, rs)
    rid = rule(db, rs)
    r = run(db, rs, "apply", "running")
    change(db, r, add_txn(db, add_account(db)), rule_id=rid)
    refused(db, lambda d: d.execute("DELETE FROM ruleset_rule WHERE id = ?", (rid,)))
