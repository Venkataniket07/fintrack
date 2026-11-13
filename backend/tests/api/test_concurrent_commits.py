"""Imports that arrive together queue for the write lock; none fails with "database is locked". Invented data."""

import sqlite3
import threading
from pathlib import Path

import pytest

from app import config
from app.repo.db import connect
from app.services import imports, preview
from app.services.imports import CommitRequest, NewAccountRequest
from tests.api.test_preview_service import run
from tests.repo.conftest import count

FILES = ["hdfc_statement.xlsx", "sbi_statement.xlsx", "indian_bank_statement.xlsx", "axis_statement.xlsx"]


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    preview.forget_all()
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")


def test_four_commits_at_once_all_go_in(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    held = [run(db, fx, name) for name in FILES]
    results: list[object] = [None] * len(held)
    start = threading.Barrier(len(held))

    def commit(i: int) -> None:
        conn = connect()
        try:
            start.wait(20)
            req = CommitRequest(held[i].token, None, NewAccountRequest("savings", f"Account {i}"), None, True, None, False)
            results[i] = imports.commit(conn, req)
        except BaseException as e:  # the test reads what happened to each
            results[i] = e
        finally:
            conn.close()

    threads = [threading.Thread(target=commit, args=(i,)) for i in range(len(held))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(120)
    assert [type(r).__name__ for r in results] == ["CommitResult"] * len(held), results
    assert count(db, "import") == len(held)
