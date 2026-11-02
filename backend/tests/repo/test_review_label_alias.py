"""Migration 013: an answer can be about a UPI ID (its alias) and not only about a pair of rows. All data is invented."""

import sqlite3
from pathlib import Path

import pytest

from app.repo.db import MIGRATIONS, connect
from tests.repo.conftest import NOW, add_account, add_party, add_txn, count


def alias(db: sqlite3.Connection, party: int, value: str = "test.one@testbank") -> int:
    cur = db.execute("INSERT INTO party_alias (party_id, kind, value, source) VALUES (?, 'vpa', ?, 'auto')", (party, value))
    return int(cur.lastrowid or 0)


def pair_label(db: sqlite3.Connection, debit: int, credit: int, answer: str = "yes", kind: str = "missed_transfer") -> None:
    db.execute("INSERT INTO review_label (kind, debit_txn_id, credit_txn_id, answer, created_at) VALUES (?, ?, ?, ?, ?)",
               (kind, debit, credit, answer, NOW))


def alias_label(db: sqlite3.Connection, alias_id: int, answer: str = "no", kind: str = "own_vpa") -> None:
    db.execute("INSERT INTO review_label (kind, alias_id, answer, created_at) VALUES (?, ?, ?, ?)",
               (kind, alias_id, answer, NOW))


def two_rows(db: sqlite3.Connection) -> tuple[int, int]:
    a, b = add_account(db), add_account(db, name="Test Current Two")
    return add_txn(db, a, "debit", 1_000), add_txn(db, b, "credit", 1_000)


def test_an_answer_about_a_upi_id_needs_no_rows(db: sqlite3.Connection) -> None:
    al = alias(db, add_party(db))
    alias_label(db, al)
    assert tuple(db.execute("SELECT kind, alias_id, debit_txn_id, credit_txn_id, answer FROM review_label").fetchone()) == (
        "own_vpa", al, None, None, "no")


def test_an_answer_is_about_a_pair_or_an_id_never_both_or_neither(db: sqlite3.Connection) -> None:
    d, c = two_rows(db)
    al = alias(db, add_party(db))
    wrong = [("debit_txn_id, credit_txn_id, alias_id", (d, c, al)), ("debit_txn_id, alias_id", (d, al)),
             ("debit_txn_id", (d,)), ("credit_txn_id", (c,)), ("alias_id, credit_txn_id", (al, c))]
    for columns, values in wrong:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(f"INSERT INTO review_label (kind, {columns}, answer, created_at)"
                       f" VALUES ('x', {', '.join('?' * len(values))}, 'yes', ?)", (*values, NOW))
    with pytest.raises(sqlite3.IntegrityError):  # neither
        db.execute("INSERT INTO review_label (kind, answer, created_at) VALUES ('x', 'yes', ?)", (NOW,))
    assert count(db, "review_label") == 0


def test_a_upi_id_has_one_answer_per_kind(db: sqlite3.Connection) -> None:
    al = alias(db, add_party(db))
    alias_label(db, al)
    with pytest.raises(sqlite3.IntegrityError):
        alias_label(db, al, "yes")
    alias_label(db, al, "yes", kind="another_kind")
    assert count(db, "review_label") == 2


def test_an_answer_about_a_upi_id_goes_with_the_alias_and_not_with_a_row(db: sqlite3.Connection) -> None:
    d, c = two_rows(db)
    al = alias(db, add_party(db))
    alias_label(db, al)
    db.execute('DELETE FROM "transaction" WHERE id IN (?, ?)', (d, c))
    assert count(db, "review_label") == 1
    with pytest.raises(sqlite3.IntegrityError):
        alias_label(db, al + 999)
    db.execute("DELETE FROM party_alias WHERE id = ?", (al,))
    assert count(db, "review_label") == 0


def test_an_answer_about_a_pair_is_kept_as_it_was(db: sqlite3.Connection) -> None:
    d, c = two_rows(db)
    pair_label(db, d, c, "no")
    with pytest.raises(sqlite3.IntegrityError):
        pair_label(db, d, c, "yes")
    with pytest.raises(sqlite3.IntegrityError):
        pair_label(db, d, c, "skip")
    db.execute('DELETE FROM "transaction" WHERE id = ?', (c,))
    assert count(db, "review_label") == 0


def test_the_migration_keeps_every_answer_on_a_pair_with_its_id(tmp_path: Path) -> None:
    folder = tmp_path / "migrations"
    folder.mkdir()
    for p in MIGRATIONS.glob("*.sql"):
        if p.name < "013":
            (folder / p.name).write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
    path = str(tmp_path / "v12.db")
    old = connect(path, migrations_dir=folder)
    assert old.execute("PRAGMA user_version").fetchone()[0] == 12
    d1, c1 = two_rows(old)
    d2, c2 = two_rows(old)
    old.execute("INSERT INTO review_label (id, kind, debit_txn_id, credit_txn_id, answer, created_at)"
                " VALUES (7, 'missed_transfer', ?, ?, 'yes', ?), (9, 'missed_transfer', ?, ?, 'no', ?)",
                (d1, c1, NOW, d2, c2, "2026-02-01T00:00:00+00:00"))
    before = old.execute("SELECT id, kind, debit_txn_id, credit_txn_id, answer, created_at FROM review_label ORDER BY id").fetchall()
    old.close()
    conn = connect(path)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] >= 13
        assert conn.execute("SELECT id, kind, debit_txn_id, credit_txn_id, answer, created_at FROM review_label"
                            " ORDER BY id").fetchall() == before
        assert conn.execute("SELECT count(*) FROM review_label WHERE alias_id IS NOT NULL").fetchone()[0] == 0
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        alias_label(conn, alias(conn, add_party(conn)))
    finally:
        conn.close()
