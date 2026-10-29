"""Migration 008: party.entity_key marks the payee of a known business, unique when set. All data is invented."""

import sqlite3
from pathlib import Path

import pytest

from app.repo import parties
from app.repo.db import MIGRATIONS, connect
from tests.repo.conftest import add_party, count


def test_a_party_made_for_a_business_carries_its_key_and_is_found_by_it(db: sqlite3.Connection) -> None:
    p = parties.create_party(db, "merchant", "Test Shop", entity_key="testshop")
    assert parties.find_party_by_entity_key(db, "testshop") == p
    assert parties.find_party_by_entity_key(db, "other") is None


def test_a_party_made_without_a_key_has_none(db: sqlite3.Connection) -> None:
    p = parties.create_party(db, "merchant", "Test Shop")
    assert db.execute("SELECT entity_key FROM party WHERE id = ?", (p.id,)).fetchone()[0] is None
    assert parties.find_party_by_entity_key(db, "testshop") is None


def test_one_business_is_one_party(db: sqlite3.Connection) -> None:
    parties.create_party(db, "merchant", "Test Shop", entity_key="testshop")
    with pytest.raises(sqlite3.IntegrityError):
        parties.create_party(db, "merchant", "Test Shop Again", entity_key="testshop")


def test_any_number_of_parties_may_have_no_key(db: sqlite3.Connection) -> None:
    for n in range(3):
        add_party(db, f"Test Payee {n}")
    assert db.execute("SELECT count(*) FROM party WHERE entity_key IS NULL").fetchone()[0] == 4  # and the user


def test_the_migration_adds_the_column_and_leaves_every_party_as_it_was(tmp_path: Path) -> None:
    folder = tmp_path / "migrations"
    folder.mkdir()
    for p in MIGRATIONS.glob("*.sql"):
        if not p.name.startswith("008"):
            (folder / p.name).write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
    path = str(tmp_path / "v7.db")
    old = connect(path, migrations_dir=folder)
    assert old.execute("PRAGMA user_version").fetchone()[0] == 7
    add_party(old, "Test Payee One")
    add_party(old, "Test Payee Two")
    before = old.execute("SELECT id, kind, name FROM party ORDER BY id").fetchall()
    old.close()
    conn = connect(path)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 8
        assert conn.execute("SELECT id, kind, name FROM party ORDER BY id").fetchall() == before
        assert count(conn, "party") == len(before)
        assert conn.execute("SELECT count(*) FROM party WHERE entity_key IS NOT NULL").fetchone()[0] == 0
    finally:
        conn.close()
