"""Held previews, jobs and the active rules live in the process, so one process serves a database. A second one
refuses to start, in words, before it touches the database. Invented data."""

import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config, process_lock
from app.main import app


@pytest.fixture
def db_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "one.db"
    monkeypatch.setattr(config, "DB_URL", f"sqlite:///{path.as_posix()}")
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")
    return path


def test_a_second_holder_of_the_same_database_is_refused(db_file: Path) -> None:
    first = process_lock.acquire(str(db_file))
    try:
        with pytest.raises(process_lock.AlreadyServing, match="one worker"):
            process_lock.acquire(str(db_file))
    finally:
        first.release()
    process_lock.acquire(str(db_file)).release()  # free again


def test_another_database_is_not_affected(tmp_path: Path) -> None:
    a, b = process_lock.acquire(str(tmp_path / "a.db")), process_lock.acquire(str(tmp_path / "b.db"))
    a.release()
    b.release()


def test_a_process_that_holds_it_blocks_this_one(db_file: Path) -> None:
    code = (
        "import sys, time\n"
        "from app import process_lock\n"
        f"h = process_lock.acquire({str(db_file)!r})\n"
        "print('held', flush=True)\n"
        "sys.stdin.readline()\n"
    )
    other = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert other.stdout is not None and other.stdout.readline().strip() == "held"
        with pytest.raises(process_lock.AlreadyServing):
            process_lock.acquire(str(db_file))
    finally:
        assert other.stdin is not None
        other.stdin.write("\n")
        other.stdin.flush()
        other.wait(30)
    process_lock.acquire(str(db_file)).release()  # a process that has ended holds nothing


def test_the_app_will_not_start_beside_another_and_does_not_migrate(db_file: Path) -> None:
    held = process_lock.acquire(str(db_file))
    try:
        with pytest.raises(process_lock.AlreadyServing):
            with TestClient(app):
                pytest.fail("started")
        assert not db_file.exists()  # refused before the database was built
    finally:
        held.release()


def test_the_app_lets_go_when_it_stops(db_file: Path) -> None:
    with TestClient(app):
        pass
    with TestClient(app):
        pass
