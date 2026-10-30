"""Migration 009: who owns a UPI ID (a person, or the user) and the log of link saves that set it. All data is invented."""

import sqlite3
from pathlib import Path

import pytest

from app.repo.db import MIGRATIONS, connect
from tests.repo.conftest import NOW, add_account, add_party, add_txn, count


def alias(db: sqlite3.Connection, party: int, value: str = "test.one@testbank", kind: str = "vpa") -> int:
    cur = db.execute("INSERT INTO party_alias (party_id, kind, value, source) VALUES (?, ?, ?, 'auto')", (party, kind, value))
    return int(cur.lastrowid or 0)


def save(db: sqlite3.Connection, owner: int, kind: str = "link", payee: int | None = None, created: str = NOW) -> int:
    cur = db.execute("INSERT INTO link_save (kind, owner_party_id, payee_id, created_at) VALUES (?, ?, ?, ?)",
                     (kind, owner, payee, created))
    return int(cur.lastrowid or 0)


def own(db: sqlite3.Connection, alias_id: int, owner: int, save_id: int) -> None:
    db.execute("INSERT INTO clue_owner (alias_id, owner_party_id, save_id, created_at) VALUES (?, ?, ?, ?)",
               (alias_id, owner, save_id, NOW))


def tick(db: sqlite3.Connection, save_id: int, txn: int, previous: int | None = None) -> None:
    db.execute("INSERT INTO link_save_row (save_id, txn_id, prev_person_id) VALUES (?, ?, ?)", (save_id, txn, previous))


def test_a_save_owns_a_upi_id_for_a_person(db: sqlite3.Connection) -> None:
    person, payee = add_party(db, "Test Person", "person"), add_party(db)
    s = save(db, person)
    own(db, alias(db, payee), person, s)
    assert tuple(db.execute("SELECT owner_party_id, save_id FROM clue_owner").fetchone()) == (person, s)


def test_a_upi_id_has_one_owner(db: sqlite3.Connection) -> None:
    a, b, payee = add_party(db, "Test Person A", "person"), add_party(db, "Test Person B", "person"), add_party(db)
    al = alias(db, payee)
    own(db, al, a, save(db, a))
    with pytest.raises(sqlite3.IntegrityError):
        own(db, al, b, save(db, b))


def test_an_owner_needs_a_real_clue_person_and_save(db: sqlite3.Connection) -> None:
    person, payee = add_party(db, "Test Person", "person"), add_party(db)
    al, s = alias(db, payee), save(db, person)
    for args in ((al + 999, person, s), (al, person + 999, s), (al, person, s + 999)):
        with pytest.raises(sqlite3.IntegrityError):
            own(db, *args)


def test_the_user_can_own_a_upi_id(db: sqlite3.Connection) -> None:
    me = db.execute("SELECT id FROM party WHERE kind = 'self'").fetchone()[0]
    payee = add_party(db, "Test Payee Mine")
    own(db, alias(db, payee), me, save(db, me, "mine", payee))
    assert count(db, "clue_owner") == 1


def test_an_owner_goes_with_its_clue_its_person_and_its_save(db: sqlite3.Connection) -> None:
    a, b, c = (add_party(db, f"Test Person {n}", "person") for n in "ABC")
    payee = add_party(db)
    own(db, alias(db, payee, "a@testbank"), a, save(db, a))
    own(db, alias(db, payee, "b@testbank"), b, save(db, b))
    s = save(db, c)
    own(db, alias(db, payee, "c@testbank"), c, s)
    db.execute("DELETE FROM party_alias WHERE value = 'a@testbank'")
    db.execute("DELETE FROM party WHERE id = ?", (b,))
    db.execute("DELETE FROM link_save WHERE id = ?", (s,))
    assert count(db, "clue_owner") == 0


def test_a_save_has_a_known_kind_and_a_time(db: sqlite3.Connection) -> None:
    person = add_party(db, "Test Person", "person")
    for kind, created in (("guess", NOW), ("link", "yesterday"), ("", NOW)):
        with pytest.raises(sqlite3.IntegrityError):
            save(db, person, kind, created=created)
    assert db.execute("SELECT undone_at FROM link_save WHERE id = ?", (save(db, person),)).fetchone()[0] is None


def test_a_save_can_be_marked_undone_and_stays(db: sqlite3.Connection) -> None:
    person = add_party(db, "Test Person", "person")
    s = save(db, person)
    db.execute("UPDATE link_save SET undone_at = ? WHERE id = ?", (NOW, s))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("UPDATE link_save SET undone_at = 'later' WHERE id = ?", (s,))
    assert count(db, "link_save") == 1


def test_a_marked_payee_stays_in_the_log_when_it_goes(db: sqlite3.Connection) -> None:
    me = db.execute("SELECT id FROM party WHERE kind = 'self'").fetchone()[0]
    payee = add_party(db, "Test Payee Mine")
    save(db, me, "mine", payee)
    db.execute("DELETE FROM party WHERE id = ?", (payee,))
    assert db.execute("SELECT payee_id FROM link_save").fetchone()[0] is None


def test_a_save_remembers_each_row_it_set_and_the_person_it_had(db: sqlite3.Connection) -> None:
    a, b = add_party(db, "Test Person A", "person"), add_party(db, "Test Person B", "person")
    acc = add_account(db)
    t1, t2 = add_txn(db, acc), add_txn(db, acc, balance=1)
    s = save(db, b)
    tick(db, s, t1)
    tick(db, s, t2, previous=a)
    assert db.execute("SELECT txn_id, prev_person_id FROM link_save_row ORDER BY txn_id").fetchall() == [(t1, None), (t2, a)]
    with pytest.raises(sqlite3.IntegrityError):
        tick(db, s, t1)


def test_a_row_may_be_set_by_more_than_one_save(db: sqlite3.Connection) -> None:
    a, b = add_party(db, "Test Person A", "person"), add_party(db, "Test Person B", "person")
    t = add_txn(db, add_account(db))
    tick(db, save(db, a), t)
    tick(db, save(db, b), t, previous=a)
    assert count(db, "link_save_row") == 2


def test_a_saved_row_needs_a_real_save_and_row(db: sqlite3.Connection) -> None:
    person = add_party(db, "Test Person", "person")
    t, s = add_txn(db, add_account(db)), save(db, person)
    for args in ((s + 999, t), (s, t + 999)):
        with pytest.raises(sqlite3.IntegrityError):
            tick(db, *args)


def test_a_saved_row_goes_with_its_row_or_its_save_and_its_old_person_may_go(db: sqlite3.Connection) -> None:
    a, b = add_party(db, "Test Person A", "person"), add_party(db, "Test Person B", "person")
    acc = add_account(db)
    t1, t2 = add_txn(db, acc), add_txn(db, acc, balance=1)
    s1, s2 = save(db, b), save(db, b)
    tick(db, s1, t1)
    tick(db, s2, t2, previous=a)
    db.execute("DELETE FROM party WHERE id = ?", (a,))
    assert db.execute("SELECT prev_person_id FROM link_save_row WHERE save_id = ?", (s2,)).fetchone()[0] is None
    db.execute('DELETE FROM "transaction" WHERE id = ?', (t1,))
    db.execute("DELETE FROM link_save WHERE id = ?", (s2,))
    assert count(db, "link_save_row") == 0


def test_the_migration_adds_empty_tables_and_leaves_every_party_alias_and_row_as_it_was(tmp_path: Path) -> None:
    folder = tmp_path / "migrations"
    folder.mkdir()
    for p in MIGRATIONS.glob("*.sql"):
        if p.name < "009":
            (folder / p.name).write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
    path = str(tmp_path / "v8.db")
    old = connect(path, migrations_dir=folder)
    assert old.execute("PRAGMA user_version").fetchone()[0] == 8
    payee = add_party(old, "Test Payee One")
    alias(old, payee)
    add_txn(old, add_account(old))
    shown = {"party": "id, kind, name, entity_key", "party_alias": "*", "transaction": "*"}  # party gained a column in 011
    before = {t: old.execute(f'SELECT {cols} FROM "{t}" ORDER BY 1').fetchall() for t, cols in shown.items()}
    old.close()
    conn = connect(path)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] >= 9
        for t, rows in before.items():
            assert conn.execute(f'SELECT {shown[t]} FROM "{t}" ORDER BY 1').fetchall() == rows
        assert [count(conn, t) for t in ("clue_owner", "link_save", "link_save_row")] == [0, 0, 0]
    finally:
        conn.close()
