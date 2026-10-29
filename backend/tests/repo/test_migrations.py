"""connect() applies backend/migrations/NNN_*.sql after schema.sql (version 1), in order, once each."""

import re
import sqlite3
from pathlib import Path

import pytest

from app.repo.db import MIGRATIONS, SCHEMA, connect
from tests.repo.conftest import add_account, add_party, add_txn, count


def version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def write(folder: Path, name: str, sql: str) -> None:
    folder.mkdir(exist_ok=True)
    (folder / name).write_text(sql, encoding="utf-8")


def shape(conn: sqlite3.Connection) -> set[tuple[str, str]]:
    rows = conn.execute("SELECT name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'").fetchall()
    return {(n, " ".join(s.split())) for n, s in rows}


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "migrations"


def test_the_real_migrations_folder_exists_and_is_empty_of_gaps() -> None:
    assert MIGRATIONS.is_dir()
    numbers = sorted(int(p.name[:3]) for p in MIGRATIONS.glob("*.sql"))
    assert numbers == list(range(2, 2 + len(numbers)))


def test_applied_once_and_in_order(tmp_path: Path, folder: Path) -> None:
    write(folder, "002_first.sql", "CREATE TABLE step (n INTEGER); INSERT INTO step VALUES (2);")
    write(folder, "003_second.sql", "INSERT INTO step VALUES (3);")
    path = str(tmp_path / "m.db")
    conn = connect(path, migrations_dir=folder)
    assert version(conn) == 3
    assert [r[0] for r in conn.execute("SELECT n FROM step ORDER BY rowid")] == [2, 3]
    conn.close()

    conn = connect(path, migrations_dir=folder)  # reopening applies nothing again
    assert [r[0] for r in conn.execute("SELECT n FROM step ORDER BY rowid")] == [2, 3]
    conn.close()


def test_a_database_at_an_older_version_gets_only_the_newer_ones(tmp_path: Path, folder: Path) -> None:
    write(folder, "002_first.sql", "CREATE TABLE step (n INTEGER); INSERT INTO step VALUES (2);")
    path = str(tmp_path / "old.db")
    connect(path, migrations_dir=folder).close()
    write(folder, "003_second.sql", "INSERT INTO step VALUES (3);")
    conn = connect(path, migrations_dir=folder)
    assert version(conn) == 3
    assert [r[0] for r in conn.execute("SELECT n FROM step ORDER BY rowid")] == [2, 3]
    conn.close()


def test_a_failing_migration_rolls_back_and_keeps_the_version(tmp_path: Path, folder: Path) -> None:
    write(folder, "002_ok.sql", "CREATE TABLE step (n INTEGER);")
    path = str(tmp_path / "f.db")
    connect(path, migrations_dir=folder).close()
    write(folder, "003_bad.sql", "INSERT INTO step VALUES (3); INSERT INTO no_such_table VALUES (1);")
    with pytest.raises(sqlite3.OperationalError, match="no_such_table"):
        connect(path, migrations_dir=folder)
    raw = sqlite3.connect(path)
    assert version(raw) == 2
    assert raw.execute("SELECT count(*) FROM step").fetchone()[0] == 0  # the first statement was undone
    raw.close()


def test_a_failing_migration_leaves_earlier_ones_applied(tmp_path: Path, folder: Path) -> None:
    write(folder, "002_ok.sql", "CREATE TABLE step (n INTEGER);")
    write(folder, "003_bad.sql", "SELECT * FROM no_such_table;")
    path = str(tmp_path / "p.db")
    with pytest.raises(sqlite3.OperationalError):
        connect(path, migrations_dir=folder)
    raw = sqlite3.connect(path)
    assert version(raw) == 2
    raw.close()


@pytest.mark.parametrize("names", [["003_skips_two.sql"], ["002_a.sql", "004_c.sql"], ["002_a.sql", "002_b.sql"]])
def test_a_gap_or_duplicate_is_refused_before_the_database_is_touched(
    tmp_path: Path, folder: Path, names: list[str]
) -> None:
    for n in names:
        write(folder, n, "SELECT 1;")
    path = tmp_path / "g.db"
    with pytest.raises(RuntimeError, match="numbers"):
        connect(str(path), migrations_dir=folder)
    assert not path.exists() or path.stat().st_size == 0


def test_a_misnamed_file_is_refused_not_skipped(tmp_path: Path, folder: Path) -> None:
    write(folder, "2_short.sql", "SELECT 1;")
    with pytest.raises(RuntimeError, match="NNN_name.sql"):
        connect(str(tmp_path / "n.db"), migrations_dir=folder)


def test_a_database_newer_than_the_migrations_is_refused(tmp_path: Path, folder: Path) -> None:
    write(folder, "002_ok.sql", "CREATE TABLE step (n INTEGER);")
    path = str(tmp_path / "newer.db")
    connect(path, migrations_dir=folder).close()
    folder.joinpath("002_ok.sql").unlink()
    with pytest.raises(RuntimeError, match="newer"):
        connect(path, migrations_dir=folder)


def test_data_survives_a_migration(tmp_path: Path, folder: Path) -> None:
    path = str(tmp_path / "d.db")
    conn = connect(path, migrations_dir=folder)  # folder does not exist yet: no migrations
    add_account(conn)
    conn.close()
    write(folder, "002_col.sql", "ALTER TABLE account ADD COLUMN note TEXT;")
    conn = connect(path, migrations_dir=folder)
    assert count(conn, "account") == 1
    assert conn.execute("SELECT note FROM account").fetchone() == (None,)
    conn.close()


def test_a_fresh_database_equals_schema_plus_all_migrations(tmp_path: Path, folder: Path) -> None:
    sql2 = "ALTER TABLE account ADD COLUMN note TEXT;"
    sql3 = "CREATE TABLE extra (id INTEGER PRIMARY KEY, label TEXT NOT NULL);"
    write(folder, "002_note.sql", sql2)
    write(folder, "003_extra.sql", sql3)
    fresh = connect(str(tmp_path / "fresh.db"), migrations_dir=folder)

    by_hand = sqlite3.connect(tmp_path / "hand.db")
    by_hand.executescript(SCHEMA.read_text(encoding="utf-8"))
    by_hand.executescript(sql2 + sql3)
    assert shape(fresh) == shape(by_hand)
    assert version(fresh) == 3
    fresh.close()
    by_hand.close()


def test_002_adds_note_and_party_source_to_a_version_1_database_with_rows(tmp_path: Path) -> None:
    path = str(tmp_path / "v1.db")
    conn = connect(path, migrations_dir=tmp_path / "none")  # schema.sql only: a database from before 9R
    assert version(conn) == 1
    tid = add_txn(conn, add_account(conn))
    conn.close()

    conn = connect(path)
    assert version(conn) >= 2
    assert conn.execute('SELECT note, party_source FROM "transaction" WHERE id = ?', (tid,)).fetchone() == (None, None)
    assert count(conn, "transaction") == 1
    conn.close()


@pytest.mark.parametrize("note", ["", "x" * 501])
def test_a_note_is_null_or_1_to_500_characters(db: sqlite3.Connection, note: str) -> None:
    tid = add_txn(db, add_account(db))
    db.execute('UPDATE "transaction" SET note = ? WHERE id = ?', ("x" * 500, tid))  # the longest allowed
    with pytest.raises(sqlite3.IntegrityError):
        db.execute('UPDATE "transaction" SET note = ? WHERE id = ?', (note, tid))


def test_party_source_is_auto_manual_or_null(db: sqlite3.Connection) -> None:
    tid = add_txn(db, add_account(db))
    for ok in ("auto", "manual", None):
        db.execute('UPDATE "transaction" SET party_source = ? WHERE id = ?', (ok, tid))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute('UPDATE "transaction" SET party_source = ? WHERE id = ?', ("rule", tid))


def plan(conn: sqlite3.Connection, sql: str, *params: object) -> str:
    return " | ".join(r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + sql, params))


def test_003_adds_the_date_and_party_indexes_to_a_version_2_database_with_rows(tmp_path: Path, folder: Path) -> None:
    write(folder, "002_note.sql", (MIGRATIONS / "002_transaction_note_and_person.sql").read_text(encoding="utf-8"))
    path = str(tmp_path / "v2.db")
    conn = connect(path, migrations_dir=folder)  # a database from before 13.4
    assert version(conn) == 2
    tid = add_txn(conn, add_account(conn))
    conn.close()

    conn = connect(path)
    assert version(conn) >= 3
    assert count(conn, "transaction") == 1 and conn.execute('SELECT id FROM "transaction"').fetchone() == (tid,)
    names = {r[1] for r in conn.execute('PRAGMA index_list("transaction")')}
    assert {"transaction_date", "transaction_party_amount", "transaction_account_date"} <= names
    assert "transaction_party" not in names  # the new party index starts with party_id, so it covers lookups by it
    conn.close()


def test_a_list_by_date_is_read_in_index_order_without_a_sort(db: sqlite3.Connection) -> None:
    text = plan(db, 'SELECT id FROM "transaction" ORDER BY txn_date DESC, id DESC LIMIT 50')
    assert "transaction_date" in text and "TEMP B-TREE" not in text


def test_a_party_total_is_read_from_the_index_alone(db: sqlite3.Connection) -> None:
    text = plan(db, 'SELECT COUNT(*), SUM(amount_paise) FROM "transaction" WHERE party_id = ? AND direction = ?', 1, "debit")
    assert "COVERING INDEX transaction_party_amount" in text


# Backup before migrating
def copies(tmp_path: Path) -> list[Path]:
    return sorted((tmp_path / "backups").glob("*.db")) if (tmp_path / "backups").is_dir() else []


def test_a_pending_migration_leaves_a_copy_with_the_old_version_and_rows(tmp_path: Path, folder: Path) -> None:
    write(folder, "002_first.sql", "CREATE TABLE step (n INTEGER);")
    path = str(tmp_path / "b.db")
    conn = connect(path, migrations_dir=folder)
    add_account(conn)
    conn.close()
    assert copies(tmp_path) == []  # a new database has nothing to protect
    write(folder, "003_second.sql", "INSERT INTO step VALUES (3);")
    connect(path, migrations_dir=folder).close()
    (copy,) = copies(tmp_path)
    assert re.fullmatch(r"b\.before-v3\.\d{4}-\d\d-\d\d_\d{6}\.db", copy.name)
    raw = sqlite3.connect(copy)
    assert version(raw) == 2
    assert count(raw, "account") == 1
    raw.close()


def test_no_copy_is_made_when_nothing_is_pending(tmp_path: Path, folder: Path) -> None:
    write(folder, "002_first.sql", "CREATE TABLE step (n INTEGER);")
    path = str(tmp_path / "c.db")
    connect(path, migrations_dir=folder).close()
    connect(path, migrations_dir=folder).close()
    assert copies(tmp_path) == []


def test_a_failed_copy_stops_the_migration_and_keeps_the_version(tmp_path: Path, folder: Path) -> None:
    write(folder, "002_first.sql", "CREATE TABLE step (n INTEGER);")
    path = str(tmp_path / "x.db")
    connect(path, migrations_dir=folder).close()
    (tmp_path / "backups").write_text("not a folder", encoding="utf-8")  # the copy cannot be made
    write(folder, "003_second.sql", "INSERT INTO step VALUES (3);")
    with pytest.raises(RuntimeError, match="back up"):
        connect(path, migrations_dir=folder)
    raw = sqlite3.connect(path)
    assert version(raw) == 2
    assert raw.execute("SELECT count(*) FROM step").fetchone()[0] == 0
    raw.close()


def test_only_the_last_three_copies_are_kept(tmp_path: Path, folder: Path) -> None:
    path = str(tmp_path / "k.db")
    connect(path, migrations_dir=folder).close()
    for n in range(2, 6):
        write(folder, f"{n:03d}_step.sql", f"CREATE TABLE step{n} (n INTEGER);")
        connect(path, migrations_dir=folder).close()
    assert [c.name.split(".")[1] for c in sorted(copies(tmp_path), key=lambda c: c.name)] == [
        "before-v3", "before-v4", "before-v5"]  # the copy made before 002 is gone


def test_copies_of_another_database_are_not_pruned(tmp_path: Path, folder: Path) -> None:
    write(folder, "002_a.sql", "CREATE TABLE a (n INTEGER);")
    other = tmp_path / "backups" / "other.before-v2.2026-01-01_000000.db"
    other.parent.mkdir()
    other.write_bytes(b"x")
    path = str(tmp_path / "m.db")
    connect(path, migrations_dir=folder).close()
    for n in range(3, 7):
        write(folder, f"{n:03d}_step.sql", f"CREATE TABLE step{n} (n INTEGER);")
        connect(path, migrations_dir=folder).close()
    assert other.exists()


def test_004_adds_review_label_to_a_version_3_database_after_making_a_copy(tmp_path: Path, folder: Path) -> None:
    for name in ("002_transaction_note_and_person.sql", "003_query_indexes.sql"):
        write(folder, name, (MIGRATIONS / name).read_text(encoding="utf-8"))
    path = str(tmp_path / "v3.db")
    conn = connect(path, migrations_dir=folder)  # a database from before the review answers
    assert version(conn) == 3
    add_txn(conn, add_account(conn))
    conn.close()

    conn = connect(path)
    assert version(conn) >= 4
    assert count(conn, "transaction") == 1 and count(conn, "review_label") == 0
    conn.close()
    (copy,) = copies(tmp_path)
    assert ".before-v4." in copy.name
    raw = sqlite3.connect(copy)
    assert version(raw) == 3
    assert "review_label" not in {r[0] for r in raw.execute("SELECT name FROM sqlite_master")}
    raw.close()


def test_005_adds_app_setting_to_a_version_4_database_after_making_a_copy(tmp_path: Path, folder: Path) -> None:
    for name in ("002_transaction_note_and_person.sql", "003_query_indexes.sql", "004_review_label.sql"):
        write(folder, name, (MIGRATIONS / name).read_text(encoding="utf-8"))
    path = str(tmp_path / "v4.db")
    conn = connect(path, migrations_dir=folder)  # a database from before the session limits were editable
    assert version(conn) == 4
    add_txn(conn, add_account(conn))
    conn.close()

    conn = connect(path)
    assert version(conn) >= 5
    assert count(conn, "transaction") == 1 and count(conn, "app_setting") == 0
    conn.close()
    (copy,) = copies(tmp_path)
    assert ".before-v5." in copy.name
    raw = sqlite3.connect(copy)
    assert version(raw) == 4
    assert "app_setting" not in {r[0] for r in raw.execute("SELECT name FROM sqlite_master")}
    raw.close()


def test_006_adds_the_recovery_columns_to_a_version_5_database_with_a_password_after_making_a_copy(
    tmp_path: Path, folder: Path
) -> None:
    for name in ("002_transaction_note_and_person.sql", "003_query_indexes.sql", "004_review_label.sql",
                 "005_app_setting.sql"):
        write(folder, name, (MIGRATIONS / name).read_text(encoding="utf-8"))
    path = str(tmp_path / "v5.db")
    conn = connect(path, migrations_dir=folder)  # a database from before the recovery code existed
    assert version(conn) == 5
    conn.execute("INSERT INTO app_auth (id, scrypt_hash, salt, scrypt_n, scrypt_r, scrypt_p, failed_count, created_at,"
                 " changed_at) VALUES (1, ?, ?, 16384, 8, 1, 3, '2026-01-01T00:00:00+00:00',"
                 " '2026-01-01T00:00:00+00:00')", ("a" * 64, "b" * 32))
    conn.close()

    conn = connect(path)
    assert version(conn) >= 6
    row = conn.execute("SELECT scrypt_hash, failed_count, recovery_hash, recovery_salt, recovery_scrypt_n,"
                       " recovery_scrypt_r, recovery_scrypt_p, recovery_created_at FROM app_auth").fetchone()
    assert tuple(row) == ("a" * 64, 3, None, None, None, None, None, None)  # the password is kept, recovery is off
    conn.close()
    (copy,) = copies(tmp_path)
    assert ".before-v6." in copy.name
    raw = sqlite3.connect(copy)
    assert version(raw) == 5
    assert "recovery_hash" not in {r[1] for r in raw.execute("PRAGMA table_info(app_auth)")}
    raw.close()


def two_rows(db: sqlite3.Connection) -> tuple[int, int]:
    a, b = add_account(db), add_account(db, name="Test Current Two")
    return add_txn(db, a, "debit", 1_000), add_txn(db, b, "credit", 1_000)


def label(db: sqlite3.Connection, debit: int, credit: int, answer: str = "yes", kind: str = "missed_transfer") -> None:
    db.execute("INSERT INTO review_label (kind, debit_txn_id, credit_txn_id, answer, created_at)"
               " VALUES (?, ?, ?, ?, '2026-01-01T00:00:00+00:00')", (kind, debit, credit, answer))


def test_a_review_label_holds_one_answer_per_pair(db: sqlite3.Connection) -> None:
    d, c = two_rows(db)
    label(db, d, c, "no")
    with pytest.raises(sqlite3.IntegrityError):
        label(db, d, c, "yes")


@pytest.mark.parametrize("answer, kind", [("skip", "missed_transfer"), ("", "missed_transfer"), ("yes", "")])
def test_a_review_label_needs_a_known_answer_and_a_kind(db: sqlite3.Connection, answer: str, kind: str) -> None:
    d, c = two_rows(db)
    with pytest.raises(sqlite3.IntegrityError):
        label(db, d, c, answer, kind)


def test_a_review_label_points_at_real_rows_and_goes_with_them(db: sqlite3.Connection) -> None:
    d, c = two_rows(db)
    with pytest.raises(sqlite3.IntegrityError):
        label(db, d, c + 999)
    label(db, d, c)
    db.execute('DELETE FROM "transaction" WHERE id = ?', (c,))
    assert count(db, "review_label") == 0


def test_007_adds_the_person_columns_to_a_version_6_database_with_rows_after_making_a_copy(
    tmp_path: Path, folder: Path
) -> None:
    for name in ("002_transaction_note_and_person.sql", "003_query_indexes.sql", "004_review_label.sql",
                 "005_app_setting.sql", "006_recovery_code.sql"):
        write(folder, name, (MIGRATIONS / name).read_text(encoding="utf-8"))
    path = str(tmp_path / "v6.db")
    conn = connect(path, migrations_dir=folder)  # a database from before a person was its own field
    assert version(conn) == 6
    payee, pat = add_party(conn), add_party(conn, "Test Pat", "person")
    tid = add_txn(conn, add_account(conn))
    conn.execute('UPDATE "transaction" SET party_id = ?, party_source = \'manual\' WHERE id = ?', (pat, tid))
    conn.close()

    conn = connect(path)
    assert version(conn) >= 7
    assert count(conn, "transaction") == 1
    row = conn.execute('SELECT party_id, party_source, person_id, person_source FROM "transaction"').fetchone()
    assert tuple(row) == (pat, "manual", None, None)  # nothing is moved by the columns alone
    assert "transaction_person" in {r[1] for r in conn.execute('PRAGMA index_list("transaction")')}
    assert payee != pat
    conn.close()
    (copy,) = copies(tmp_path)
    assert ".before-v7." in copy.name
    raw = sqlite3.connect(copy)
    assert version(raw) == 6
    assert "person_id" not in {r[1] for r in raw.execute('PRAGMA table_info("transaction")')}
    raw.close()


def test_a_person_needs_a_source_and_a_source_is_manual_or_link(db: sqlite3.Connection) -> None:
    tid = add_txn(db, add_account(db))
    pat = add_party(db, "Test Pat", "person")
    for person, source in [(pat, "manual"), (pat, "link"), (None, "manual"), (None, None)]:
        db.execute('UPDATE "transaction" SET person_id = ?, person_source = ? WHERE id = ?', (person, source, tid))
    for person, source in [(pat, None), (pat, "auto"), (None, "rule")]:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute('UPDATE "transaction" SET person_id = ?, person_source = ? WHERE id = ?', (person, source, tid))


def test_removing_a_party_clears_the_person_it_was_but_keeps_the_choice(db: sqlite3.Connection) -> None:
    tid = add_txn(db, add_account(db))
    pat = add_party(db, "Test Pat", "person")
    db.execute('UPDATE "transaction" SET person_id = ?, person_source = \'manual\' WHERE id = ?', (pat, tid))
    db.execute("DELETE FROM party WHERE id = ?", (pat,))
    assert tuple(db.execute('SELECT person_id, person_source FROM "transaction"').fetchone()) == (None, "manual")
