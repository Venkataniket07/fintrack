"""Migration 011: a merged payee is kept and points at the one it was merged into, and each merge records what it moved so
it can be undone. All data is invented."""

import sqlite3
from pathlib import Path

import pytest

from app.repo.db import MIGRATIONS, connect
from tests.repo.conftest import NOW, add_party, count


def merge(db: sqlite3.Connection, source: int, target: int, undone: str | None = None) -> int:
    cur = db.execute("INSERT INTO party_merge (source_id, target_id, created_at, undone_at) VALUES (?, ?, ?, ?)",
                     (source, target, NOW, undone))
    return int(cur.lastrowid or 0)


def item(db: sqlite3.Connection, merge_id: int, kind: str = "alias", ref: int = 1) -> None:
    db.execute("INSERT INTO party_merge_item (merge_id, kind, ref_id) VALUES (?, ?, ?)", (merge_id, kind, ref))


def test_a_payee_points_at_nothing_until_it_is_merged(db: sqlite3.Connection) -> None:
    a, b = add_party(db, "Test Shop A"), add_party(db, "Test Shop B")
    assert db.execute("SELECT merged_into_id FROM party WHERE id = ?", (a,)).fetchone()[0] is None
    db.execute("UPDATE party SET merged_into_id = ? WHERE id = ?", (b, a))
    assert db.execute("SELECT merged_into_id FROM party WHERE id = ?", (a,)).fetchone()[0] == b


def test_a_payee_cannot_be_merged_into_itself_or_into_nothing(db: sqlite3.Connection) -> None:
    a = add_party(db, "Test Shop A")
    for target in (a, a + 999):
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE party SET merged_into_id = ? WHERE id = ?", (target, a))


def test_a_payee_that_others_were_merged_into_cannot_be_deleted(db: sqlite3.Connection) -> None:
    a, b = add_party(db, "Test Shop A"), add_party(db, "Test Shop B")
    db.execute("UPDATE party SET merged_into_id = ? WHERE id = ?", (b, a))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("DELETE FROM party WHERE id = ?", (b,))


def test_a_merge_needs_two_real_payees_and_a_time(db: sqlite3.Connection) -> None:
    a, b = add_party(db, "Test Shop A"), add_party(db, "Test Shop B")
    for args in ((a, a), (a, b + 999), (a + 999, b)):
        with pytest.raises(sqlite3.IntegrityError):
            merge(db, *args)
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO party_merge (source_id, target_id, created_at) VALUES (?, ?, 'yesterday')", (a, b))
    with pytest.raises(sqlite3.IntegrityError):
        merge(db, a, b, undone="later")
    assert count(db, "party_merge") == 0


def test_a_payee_has_one_merge_at_a_time_and_can_be_merged_again_once_it_is_undone(db: sqlite3.Connection) -> None:
    a, b, c = add_party(db, "Test Shop A"), add_party(db, "Test Shop B"), add_party(db, "Test Shop C")
    first = merge(db, a, b)
    with pytest.raises(sqlite3.IntegrityError):
        merge(db, a, c)
    db.execute("UPDATE party_merge SET undone_at = ? WHERE id = ?", (NOW, first))
    assert merge(db, a, c) != first
    assert count(db, "party_merge") == 2


def test_a_merge_goes_with_either_payee(db: sqlite3.Connection) -> None:
    a, b, c = add_party(db, "Test Shop A"), add_party(db, "Test Shop B"), add_party(db, "Test Shop C")
    m = merge(db, a, b)
    item(db, m)
    db.execute("DELETE FROM party WHERE id = ?", (a,))
    assert count(db, "party_merge") == 0 and count(db, "party_merge_item") == 0
    m = merge(db, c, b)
    db.execute("DELETE FROM party_merge WHERE id = ?", (m,))
    assert count(db, "party_merge") == 0


@pytest.mark.parametrize("kind", ["alias", "payee_row", "person_row", "owner", "series"])
def test_an_item_records_each_kind_of_thing_a_merge_moves(db: sqlite3.Connection, kind: str) -> None:
    m = merge(db, add_party(db, "Test Shop A"), add_party(db, "Test Shop B"))
    item(db, m, kind, 5)
    assert tuple(db.execute("SELECT kind, ref_id FROM party_merge_item").fetchone()) == (kind, 5)


def test_an_item_has_a_known_kind_and_is_recorded_once_per_merge(db: sqlite3.Connection) -> None:
    m = merge(db, add_party(db, "Test Shop A"), add_party(db, "Test Shop B"))
    with pytest.raises(sqlite3.IntegrityError):
        item(db, m, "account")
    item(db, m, "alias", 3)
    with pytest.raises(sqlite3.IntegrityError):
        item(db, m, "alias", 3)
    item(db, m, "payee_row", 3)  # the same number in another kind is another thing
    with pytest.raises(sqlite3.IntegrityError):
        item(db, m + 999, "alias", 4)


def test_items_go_with_their_merge(db: sqlite3.Connection) -> None:
    m = merge(db, add_party(db, "Test Shop A"), add_party(db, "Test Shop B"))
    item(db, m, "alias", 1)
    item(db, m, "payee_row", 2)
    db.execute("DELETE FROM party_merge WHERE id = ?", (m,))
    assert count(db, "party_merge_item") == 0


def test_the_migration_adds_the_column_and_tables_and_leaves_every_payee_as_it_was(tmp_path: Path) -> None:
    folder = tmp_path / "migrations"
    folder.mkdir()
    for p in MIGRATIONS.glob("*.sql"):
        if p.name < "011":
            (folder / p.name).write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
    path = str(tmp_path / "v10.db")
    old = connect(path, migrations_dir=folder)
    assert old.execute("PRAGMA user_version").fetchone()[0] == 10
    add_party(old, "Test Shop A")
    add_party(old, "Test Person B", "person")
    before = old.execute("SELECT id, kind, name, entity_key FROM party ORDER BY id").fetchall()
    old.close()
    conn = connect(path)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] >= 11
        assert conn.execute("SELECT id, kind, name, entity_key FROM party ORDER BY id").fetchall() == before
        assert conn.execute("SELECT count(*) FROM party WHERE merged_into_id IS NOT NULL").fetchone()[0] == 0
        assert [count(conn, t) for t in ("party_merge", "party_merge_item")] == [0, 0]
    finally:
        conn.close()
