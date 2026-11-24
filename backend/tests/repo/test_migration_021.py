"""Migration 021: the job queue tables. It adds tables only, on a database with rows and on an empty one, and the tables
refuse a job that makes no sense. All data is invented."""

import shutil
import sqlite3
from pathlib import Path

import pytest

from app.repo.db import MIGRATIONS, connect
from tests.repo.conftest import NOW, add_account, add_txn, insert

TABLES = {"job", "job_event"}


def old_copy(tmp_path: Path) -> Path:
    """The migrations folder as it was before 021."""
    folder = tmp_path / "before"
    folder.mkdir()
    for p in MIGRATIONS.glob("*.sql"):
        if int(p.name[:3]) < 21:
            shutil.copy(p, folder / p.name)
    return folder


def test_a_database_with_rows_keeps_them_and_gains_the_tables(tmp_path: Path) -> None:
    path = str(tmp_path / "old.db")
    conn = connect(path, migrations_dir=old_copy(tmp_path))
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 20
    add_txn(conn, add_account(conn), narration="UPI-KEPT")
    before = conn.execute('SELECT * FROM "transaction"').fetchall()
    conn.close()

    conn = connect(path)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] >= 21
        assert TABLES <= {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert conn.execute('SELECT * FROM "transaction"').fetchall() == before
        assert conn.execute("SELECT count(*) FROM job").fetchone()[0] == 0
    finally:
        conn.close()


def job(db: sqlite3.Connection, **kw: object) -> int:
    cols: dict[str, object] = {"job_type": "t", "state": "queued", "run_after": NOW, "created_at": NOW, **kw}
    return insert(db, f"INSERT INTO job ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", tuple(cols.values()))


def refused(db: sqlite3.Connection, **kw: object) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("SAVEPOINT s")
        try:
            job(db, **kw)
        finally:
            db.execute("ROLLBACK TO s")
            db.execute("RELEASE s")


def test_a_plain_queued_job_is_accepted_with_its_defaults(db: sqlite3.Connection) -> None:
    j = job(db)
    assert db.execute("SELECT state, attempts, max_attempts, lease_token, cancel_requested, payload FROM job WHERE id = ?",
                      (j,)).fetchone() == ("queued", 0, 3, 0, 0, "{}")


@pytest.mark.parametrize("kw", [
    {"state": "paused"}, {"job_type": ""}, {"payload": "[1]"}, {"payload": "not json"}, {"checkpoint": "{"},
    {"run_after": "soon"}, {"attempts": -1}, {"max_attempts": 0}, {"attempts": 4, "max_attempts": 3},
    {"idempotency_key": ""}, {"cancel_requested": 2}, {"priority": "high"},
    # a running job holds a lease, and a job that is not running holds none
    {"state": "running"}, {"state": "running", "lease_owner": "o"}, {"lease_owner": "o"},
    {"lease_expires_at": NOW},
    # only a finished job has a finish time
    {"state": "succeeded"}, {"state": "dead"}, {"state": "cancelled"}, {"finished_at": NOW},
    # a cancel can be asked of a running job and recorded on a cancelled one, nowhere else
    {"cancel_requested": 1}, {"state": "dead", "finished_at": NOW, "cancel_requested": 1},
])
def test_a_job_that_makes_no_sense_is_refused(db: sqlite3.Connection, kw: dict[str, object]) -> None:
    refused(db, **kw)


def test_a_running_job_with_a_lease_and_a_finished_one_with_a_time_are_accepted(db: sqlite3.Connection) -> None:
    job(db, state="running", lease_owner="boot:1", lease_expires_at=NOW, attempts=1, cancel_requested=1)
    job(db, state="succeeded", finished_at=NOW)
    job(db, state="cancelled", finished_at=NOW, cancel_requested=1)


def test_a_key_names_one_waiting_or_running_job_and_is_free_again_once_it_ends(db: sqlite3.Connection) -> None:
    first = job(db, idempotency_key="k")
    refused(db, idempotency_key="k")
    db.execute("UPDATE job SET state = 'succeeded', finished_at = ? WHERE id = ?", (NOW, first))
    job(db, idempotency_key="k")  # the earlier one is over
    job(db, idempotency_key="k2")
    job(db, idempotency_key=None)
    job(db, idempotency_key=None)  # no key, no limit


def test_an_event_needs_a_job_and_goes_with_it(db: sqlite3.Connection) -> None:
    j = job(db)
    db.execute("INSERT INTO job_event (job_id, at, event, from_state, to_state, attempt) VALUES (?, ?, 'enqueued', NULL, 'queued', 0)",
               (j, NOW))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO job_event (job_id, at, event, to_state, attempt) VALUES (999, ?, 'x', 'queued', 0)", (NOW,))
    db.execute("DELETE FROM job WHERE id = ?", (j,))
    assert db.execute("SELECT count(*) FROM job_event").fetchone()[0] == 0
