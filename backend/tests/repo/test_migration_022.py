"""Migration 022: the schedule table. It adds a table only, on a database with rows and on an empty one, and the table
refuses a schedule that makes no sense. All data is invented."""

import shutil
import sqlite3
from pathlib import Path

import pytest

from app.repo.db import MIGRATIONS, connect
from tests.repo.conftest import NOW, add_account, add_txn, insert


def old_copy(tmp_path: Path) -> Path:
    """The migrations folder as it was before 022."""
    folder = tmp_path / "before"
    folder.mkdir()
    for p in MIGRATIONS.glob("*.sql"):
        if int(p.name[:3]) < 22:
            shutil.copy(p, folder / p.name)
    return folder


def test_a_database_with_rows_keeps_them_and_gains_the_table_empty(tmp_path: Path) -> None:
    path = str(tmp_path / "old.db")
    conn = connect(path, migrations_dir=old_copy(tmp_path))
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 21
    add_txn(conn, add_account(conn), narration="UPI-KEPT")
    before = conn.execute('SELECT * FROM "transaction"').fetchall()
    conn.close()

    conn = connect(path)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] >= 22
        assert conn.execute('SELECT * FROM "transaction"').fetchall() == before
        assert conn.execute("SELECT count(*) FROM schedule").fetchone()[0] == 0
    finally:
        conn.close()


def schedule(db: sqlite3.Connection, **kw: object) -> int:
    cols: dict[str, object] = {"name": f"s{len(kw)}-{id(kw)}", "job_type": "t", "kind": "interval", "interval_seconds": 60,
                               "next_run_at": NOW, "created_at": NOW, **kw}
    return insert(db, f"INSERT INTO schedule ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", tuple(cols.values()))


def refused(db: sqlite3.Connection, **kw: object) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("SAVEPOINT s")
        try:
            schedule(db, **kw)
        finally:
            db.execute("ROLLBACK TO s")
            db.execute("RELEASE s")


def test_an_interval_and_a_daily_schedule_are_accepted_with_their_defaults(db: sqlite3.Connection) -> None:
    a = schedule(db, name="a")
    schedule(db, name="b", kind="daily_at", interval_seconds=None, daily_at="03:30")
    assert db.execute("SELECT catch_up, catch_up_limit, enabled, payload, last_run_at FROM schedule WHERE id = ?",
                      (a,)).fetchone() == ("run_once", 3, 1, "{}", None)


@pytest.mark.parametrize("kw", [
    {"name": ""}, {"job_type": ""}, {"kind": "weekly"}, {"payload": "[1]"}, {"next_run_at": "soon"}, {"catch_up": "all"},
    {"catch_up_limit": 0}, {"enabled": 2}, {"interval_seconds": 0}, {"interval_seconds": "often"},
    # an interval schedule has an interval and no time of day, a daily one the reverse
    {"interval_seconds": None}, {"daily_at": "03:30"},
    {"kind": "daily_at"}, {"kind": "daily_at", "interval_seconds": None},
    {"kind": "daily_at", "interval_seconds": None, "daily_at": "24:00"},
    {"kind": "daily_at", "interval_seconds": None, "daily_at": "3:30"},
    {"kind": "daily_at", "interval_seconds": None, "daily_at": "03:60"},
    {"kind": "daily_at", "interval_seconds": 60, "daily_at": "03:30"},
])
def test_a_schedule_that_makes_no_sense_is_refused(db: sqlite3.Connection, kw: dict[str, object]) -> None:
    refused(db, **kw)


def test_a_name_belongs_to_one_schedule(db: sqlite3.Connection) -> None:
    schedule(db, name="same")
    refused(db, name="same")
