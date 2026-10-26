"""repo.db.connect(): pragmas, building a fresh DB, and refusing databases it does not own."""

import sqlite3
import threading
from pathlib import Path

import pytest

from app import config
from app.repo.db import SCHEMA, SCHEMA_VERSION, connect, db_path, latest_version
from tests.repo.conftest import add_account, count


def version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def test_fresh_file_is_built_with_pragmas_set(tmp_path: Path) -> None:
    conn = connect(str(tmp_path / "new.db"))
    assert version(conn) == latest_version()  # schema.sql, then every migration
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("SELECT kind FROM party").fetchall() == [("self",)]
    conn.close()


def test_schema_version_constant_matches_schema_sql() -> None:
    assert f"PRAGMA user_version = {SCHEMA_VERSION};" in SCHEMA.read_text(encoding="utf-8")


def test_reopening_keeps_data_and_does_not_reapply(tmp_path: Path) -> None:
    path = str(tmp_path / "again.db")
    conn = connect(path)
    add_account(conn)
    conn.close()
    conn = connect(path)
    assert (count(conn, "party"), count(conn, "account")) == (1, 1)
    conn.close()


def test_autocommit_so_writes_are_never_left_pending(tmp_path: Path) -> None:
    conn = connect(str(tmp_path / "ac.db"))
    assert conn.isolation_level is None
    add_account(conn)
    assert not conn.in_transaction
    conn.close()


def test_newer_schema_is_refused_and_left_alone(tmp_path: Path) -> None:
    path = tmp_path / "newer.db"
    raw = sqlite3.connect(path)
    raw.execute(f"PRAGMA user_version = {latest_version() + 1}")
    raw.close()
    with pytest.raises(RuntimeError, match="newer"):
        connect(str(path))
    raw = sqlite3.connect(path)
    assert raw.execute("PRAGMA journal_mode").fetchone()[0] != "wal"
    assert raw.execute("SELECT count(*) FROM sqlite_master").fetchone()[0] == 0
    raw.close()


def test_unversioned_database_with_tables_is_refused(tmp_path: Path) -> None:
    # e.g. ref_test.db from the old app: never add v2 tables to it
    path = tmp_path / "old.db"
    raw = sqlite3.connect(path)
    raw.execute("CREATE TABLE transactions (id INTEGER PRIMARY KEY)")
    raw.close()
    with pytest.raises(RuntimeError, match="not a FinTrack v2"):
        connect(str(path))
    raw = sqlite3.connect(path)
    assert raw.execute("SELECT name FROM sqlite_master").fetchall() == [("transactions",)]
    raw.close()


@pytest.mark.parametrize("url, path", [
    ("sqlite:///C:/data/fintrack_v2.db", "C:/data/fintrack_v2.db"),
    ("sqlite:///fintrack_v2.db", "fintrack_v2.db"),
    ("C:/data/fintrack_v2.db", "C:/data/fintrack_v2.db"),
])
def test_db_path_accepts_sqlite_url_or_plain_path(url: str, path: str) -> None:
    assert db_path(url) == path


@pytest.mark.parametrize("url", ["postgresql://localhost/fintrack", "sqlite:///", ""])
def test_db_path_rejects_other_schemes_and_empty(url: str) -> None:
    with pytest.raises(ValueError):
        db_path(url)


def test_default_db_is_v2_file_at_project_root() -> None:
    root = Path(__file__).resolve().parents[3]
    assert config.DEFAULT_DB == root / "fintrack_v2.db"


def test_connect_without_url_uses_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "configured.db"
    monkeypatch.setattr(config, "DB_URL", f"sqlite:///{path.as_posix()}")
    connect().close()
    assert path.exists()


def test_a_connection_can_be_used_from_another_thread(tmp_path: Path) -> None:
    """FastAPI opens a request's connection, runs the route and closes it on whichever worker threads are
    free, so the three steps often run on different threads (one connection per request, never shared)."""
    conn = connect(str(tmp_path / "threads.db"))
    seen: list[object] = []
    errors: list[BaseException] = []

    def use() -> None:
        try:
            seen.append(conn.execute("SELECT count(*) FROM party").fetchone()[0])
            conn.close()
        except BaseException as e:  # reported by the assert below, not swallowed by the thread
            errors.append(e)

    t = threading.Thread(target=use)
    t.start()
    t.join()
    assert errors == []
    assert seen == [1]
