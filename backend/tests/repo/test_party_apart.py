"""Migration 014: a pair of payees the user said are not one business is remembered, so the pair is not offered for a
merge again. All data is invented."""

import sqlite3
from pathlib import Path

import pytest

from app.repo import parties
from app.repo.db import MIGRATIONS, connect
from tests.repo.conftest import NOW, add_party, count


def test_a_pair_is_stored_once_whichever_way_round_it_is_given(db: sqlite3.Connection) -> None:
    a, b = add_party(db, "Test Shop A"), add_party(db, "Test Shop B")
    assert parties.keep_apart(db, a, b) is True
    assert parties.keep_apart(db, b, a) is False
    assert parties.keep_apart(db, a, b) is False
    assert count(db, "party_apart") == 1
    assert parties.are_apart(db, a, b) and parties.are_apart(db, b, a)


def test_a_pair_that_was_not_kept_apart_is_not_apart(db: sqlite3.Connection) -> None:
    a, b, c = add_party(db, "Test Shop A"), add_party(db, "Test Shop B"), add_party(db, "Test Shop C")
    parties.keep_apart(db, a, b)
    assert not parties.are_apart(db, a, c)
    assert not parties.are_apart(db, b, c)


def test_the_pair_can_be_taken_back_once(db: sqlite3.Connection) -> None:
    a, b = add_party(db, "Test Shop A"), add_party(db, "Test Shop B")
    parties.keep_apart(db, a, b)
    assert parties.undo_keep_apart(db, b, a) is True
    assert parties.undo_keep_apart(db, a, b) is False
    assert not parties.are_apart(db, a, b)
    assert count(db, "party_apart") == 0


def test_a_payee_is_not_kept_apart_from_itself_or_from_nothing(db: sqlite3.Connection) -> None:
    a = add_party(db, "Test Shop A")
    for other in (a, a + 999):
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO party_apart (low_id, high_id, created_at) VALUES (?, ?, ?)",
                       (min(a, other), max(a, other), NOW))
    assert count(db, "party_apart") == 0


def test_the_table_refuses_a_pair_stored_the_wrong_way_round_and_a_bad_time(db: sqlite3.Connection) -> None:
    a, b = add_party(db, "Test Shop A"), add_party(db, "Test Shop B")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO party_apart (low_id, high_id, created_at) VALUES (?, ?, ?)", (b, a, NOW))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO party_apart (low_id, high_id, created_at) VALUES (?, ?, 'yesterday')", (a, b))


def test_the_answer_goes_with_either_payee(db: sqlite3.Connection) -> None:
    a, b, c = add_party(db, "Test Shop A"), add_party(db, "Test Shop B"), add_party(db, "Test Shop C")
    parties.keep_apart(db, a, b)
    parties.keep_apart(db, b, c)
    db.execute("DELETE FROM party WHERE id = ?", (b,))
    assert count(db, "party_apart") == 0


def test_the_migration_adds_the_table_and_leaves_every_payee_as_it_was(tmp_path: Path) -> None:
    folder = tmp_path / "migrations"
    folder.mkdir()
    for p in MIGRATIONS.glob("*.sql"):
        if p.name < "014":
            (folder / p.name).write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
    path = str(tmp_path / "v13.db")
    old = connect(path, migrations_dir=folder)
    assert old.execute("PRAGMA user_version").fetchone()[0] == 13
    add_party(old, "Test Shop A")
    add_party(old, "Test Person B", "person")
    before = old.execute("SELECT id, kind, name, entity_key, merged_into_id FROM party ORDER BY id").fetchall()
    old.close()
    conn = connect(path)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] >= 14
        assert conn.execute("SELECT id, kind, name, entity_key, merged_into_id FROM party ORDER BY id").fetchall() == before
        assert count(conn, "party_apart") == 0
    finally:
        conn.close()
