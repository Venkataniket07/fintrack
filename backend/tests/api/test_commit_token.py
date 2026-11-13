"""A preview token buys one commit. Invented data."""

import sqlite3
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from app.repo import transactions
from app.repo.db import connect
from app.services import imports, preview
from app.services.imports import CommitError, CommitRequest
from tests.api.test_preview_service import make_account, run
from tests.repo.conftest import count


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    preview.forget_all()
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [])


def go(conn: sqlite3.Connection, token: str, account_id: int | None) -> imports.CommitResult:
    return imports.commit(conn, CommitRequest(token, account_id, None, None, False, None, False))


def imports_made(db: sqlite3.Connection) -> int:
    return count(db, "import")


def test_the_same_token_cannot_commit_twice(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    p = run(db, fx, "hdfc_statement.xlsx")
    go(db, p.token, acc)
    rows = count(db, "transaction")
    with pytest.raises(preview.PreviewExpired):
        go(db, p.token, acc)
    assert (imports_made(db), count(db, "transaction")) == (1, rows)
    with pytest.raises(preview.PreviewExpired):
        preview.held(p.token)


def test_a_refusal_keeps_the_preview_so_the_user_can_choose_again(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    p = run(db, fx, "hdfc_statement.xlsx")
    with pytest.raises(CommitError):
        go(db, p.token, None)  # no account chosen
    assert go(db, p.token, acc).rows == p.rows


def test_a_write_that_fails_keeps_the_preview(db: sqlite3.Connection, fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    acc = make_account(db)
    p = run(db, fx, "hdfc_statement.xlsx")
    real = transactions.insert_import

    def broken(*_: object, **__: object) -> transactions.ImportResult:
        raise RuntimeError("disk full")

    monkeypatch.setattr(transactions, "insert_import", broken)
    with pytest.raises(RuntimeError):
        go(db, p.token, acc)
    assert imports_made(db) == 0
    monkeypatch.setattr(transactions, "insert_import", real)
    assert go(db, p.token, acc).rows == p.rows


def test_two_commits_at_once_make_one_import(db: sqlite3.Connection, fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    acc = make_account(db)
    p = run(db, fx, "hdfc_statement.xlsx")
    started, go_on = threading.Event(), threading.Event()
    real = imports._write

    def slow(*args: object, **kwargs: object) -> imports.CommitResult:
        started.set()
        assert go_on.wait(20)
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(imports, "_write", slow)
    won: list[imports.CommitResult] = []

    def first() -> None:
        conn = connect()
        try:
            won.append(go(conn, p.token, acc))
        finally:
            conn.close()

    worker = threading.Thread(target=first)
    worker.start()
    assert started.wait(20)
    with pytest.raises(preview.PreviewExpired):
        go(db, p.token, acc)  # the first is mid-write
    go_on.set()
    worker.join(30)
    assert len(won) == 1 and imports_made(db) == 1


def test_the_api_answers_410_to_a_second_commit(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    token = client.post("/api/imports/preview", files={"file": ("hdfc_statement.xlsx", fx["hdfc_statement.xlsx"])}).json()["token"]
    body = {"token": token, "new_account": {"kind": "savings", "name": "Main"}}
    assert client.post("/api/imports/commit", json=body).status_code == 200
    again = client.post("/api/imports/commit", json=body)
    assert again.status_code == 410 and again.json()["detail"]["code"] == "preview_expired"
    assert imports_made(db) == 1
