"""Migration 012: a series a merge folded into another one is kept and points at it. All data is invented."""

import sqlite3
from pathlib import Path

import pytest

from app.repo.db import MIGRATIONS, connect
from tests.repo.conftest import NOW, add_account, add_party, count, insert


def series(db: sqlite3.Connection, acc: int, party: int, amount: int = 50000) -> int:
    return insert(
        db,
        "INSERT INTO recurring_series (account_id, party_id, direction, cadence, expected_amount_paise, status,"
        " created_at) VALUES (?, ?, 'debit', 'monthly', ?, 'suggested', ?)", (acc, party, amount, NOW))


def test_a_series_stands_on_its_own_until_it_is_folded_into_another(db: sqlite3.Connection) -> None:
    acc = add_account(db)
    kept, dropped = series(db, acc, add_party(db, "Test Shop One")), series(db, acc, add_party(db, "Test Shop Two"))
    assert db.execute("SELECT dropped_into_id FROM recurring_series WHERE id = ?", (dropped,)).fetchone()[0] is None
    db.execute("UPDATE recurring_series SET dropped_into_id = ? WHERE id = ?", (kept, dropped))
    assert db.execute("SELECT dropped_into_id FROM recurring_series WHERE id = ?", (dropped,)).fetchone()[0] == kept


def test_a_series_cannot_be_folded_into_itself_or_into_nothing(db: sqlite3.Connection) -> None:
    s = series(db, add_account(db), add_party(db))
    for target in (s, s + 999):
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE recurring_series SET dropped_into_id = ? WHERE id = ?", (target, s))


def test_a_series_that_others_were_folded_into_cannot_be_deleted(db: sqlite3.Connection) -> None:
    acc = add_account(db)
    kept, dropped = series(db, acc, add_party(db, "Test Shop One")), series(db, acc, add_party(db, "Test Shop Two"))
    db.execute("UPDATE recurring_series SET dropped_into_id = ? WHERE id = ?", (kept, dropped))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("DELETE FROM recurring_series WHERE id = ?", (kept,))
    db.execute("DELETE FROM recurring_series WHERE id = ?", (dropped,))
    db.execute("DELETE FROM recurring_series WHERE id = ?", (kept,))
    assert count(db, "recurring_series") == 0


def test_the_migration_adds_the_column_and_leaves_every_series_as_it_was(tmp_path: Path) -> None:
    folder = tmp_path / "migrations"
    folder.mkdir()
    for p in MIGRATIONS.glob("*.sql"):
        if p.name < "012":
            (folder / p.name).write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
    path = str(tmp_path / "v11.db")
    old = connect(path, migrations_dir=folder)
    assert old.execute("PRAGMA user_version").fetchone()[0] == 11
    acc = add_account(old)
    series(old, acc, add_party(old, "Test Shop One"))
    series(old, acc, add_party(old, "Test Shop Two"), 70000)
    before = old.execute("SELECT id, account_id, party_id, cadence, expected_amount_paise, status FROM recurring_series"
                         " ORDER BY id").fetchall()
    old.close()
    conn = connect(path)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] >= 12
        assert conn.execute("SELECT id, account_id, party_id, cadence, expected_amount_paise, status"
                            " FROM recurring_series ORDER BY id").fetchall() == before
        assert conn.execute("SELECT count(*) FROM recurring_series WHERE dropped_into_id IS NOT NULL").fetchone()[0] == 0
    finally:
        conn.close()
