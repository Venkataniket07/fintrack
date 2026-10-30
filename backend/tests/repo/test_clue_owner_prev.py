"""Migration 010: the owner a UPI ID had before a later save took it over, so Undo can give it back. All data is
invented."""

import sqlite3
from pathlib import Path

import pytest

from app.repo.db import MIGRATIONS, connect
from tests.repo.conftest import NOW, add_party, count
from tests.repo.test_clue_owner import alias, own, save


def keep(db: sqlite3.Connection, alias_id: int, owner: int, saved: int, taken_by: int) -> None:
    db.execute("INSERT INTO clue_owner_prev (alias_id, owner_party_id, save_id, taken_by_save_id, created_at)"
               " VALUES (?, ?, ?, ?, ?)", (alias_id, owner, saved, taken_by, NOW))


def test_a_takeover_keeps_the_owner_it_replaced(db: sqlite3.Connection) -> None:
    a, b, payee = add_party(db, "Test Person A", "person"), add_party(db, "Test Person B", "person"), add_party(db)
    al, s1, s2 = alias(db, payee), save(db, a), save(db, b)
    own(db, al, a, s1)
    keep(db, al, a, s1, s2)
    assert tuple(db.execute("SELECT owner_party_id, save_id, taken_by_save_id FROM clue_owner_prev").fetchone()) == (a, s1, s2)


def test_a_save_takes_over_a_upi_id_once(db: sqlite3.Connection) -> None:
    a, b, payee = add_party(db, "Test Person A", "person"), add_party(db, "Test Person B", "person"), add_party(db)
    al, s1, s2 = alias(db, payee), save(db, a), save(db, b)
    keep(db, al, a, s1, s2)
    with pytest.raises(sqlite3.IntegrityError):
        keep(db, al, b, s2, s2)


def test_an_entry_needs_a_real_clue_person_and_saves(db: sqlite3.Connection) -> None:
    a, payee = add_party(db, "Test Person A", "person"), add_party(db)
    al, s1, s2 = alias(db, payee), save(db, a), save(db, a)
    for args in ((al + 999, a, s1, s2), (al, a + 999, s1, s2), (al, a, s1 + 999, s2), (al, a, s1, s2 + 999)):
        with pytest.raises(sqlite3.IntegrityError):
            keep(db, *args)


def test_entries_go_with_the_save_person_or_clue_they_belong_to(db: sqlite3.Connection) -> None:
    a, b, payee = add_party(db, "Test Person A", "person"), add_party(db, "Test Person B", "person"), add_party(db)
    al, s1, s2 = alias(db, payee), save(db, a), save(db, b)
    keep(db, al, a, s1, s2)
    db.execute("DELETE FROM link_save WHERE id = ?", (s2,))
    assert count(db, "clue_owner_prev") == 0


def test_the_migration_adds_the_table_and_leaves_the_owners_as_they_were(tmp_path: Path) -> None:
    folder = tmp_path / "migrations"
    folder.mkdir()
    for p in MIGRATIONS.glob("*.sql"):
        if p.name < "010":
            (folder / p.name).write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
    path = str(tmp_path / "v9.db")
    old = connect(path, migrations_dir=folder)
    person = add_party(old, "Test Person A", "person")
    own(old, alias(old, add_party(old)), person, save(old, person))
    old.commit()
    before = old.execute("SELECT alias_id, owner_party_id, save_id FROM clue_owner").fetchall()
    old.close()
    conn = connect(path)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] >= 10
        assert conn.execute("SELECT alias_id, owner_party_id, save_id FROM clue_owner").fetchall() == before
        assert count(conn, "clue_owner_prev") == 0
    finally:
        conn.close()
