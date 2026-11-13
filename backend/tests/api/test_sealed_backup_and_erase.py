"""A backup sealed with a passphrase, the tool that opens it, and "erase all data". Invented data."""

import sqlite3
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import backup_crypt, config, storage
from app.repo import transactions
from app.repo.db import BACKUPS_DIRNAME
from app.repo.transactions import NewTxn
from app.services import auth, preview
from app.tools import open_backup
from tests.api.conftest import PASSWORD
from tests.api.test_backup_api import add_import, savings

PHRASE = "a long backup passphrase"


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr(backup_crypt, "_N_LOG2", 10)  # the real key costs 128 MiB per guess


def some_data(db: sqlite3.Connection) -> int:
    acc = savings(db)
    return add_import(db, acc, [NewTxn("2026-01-05", "debit", 1_000, 9_000, "TEST SHOP ONE", None)], b"kept statement", "a")


def test_a_sealed_backup_holds_no_plain_data_and_opens_to_the_zip(client: TestClient, db: sqlite3.Connection,
                                                                 tmp_path: Path) -> None:
    some_data(db)
    r = client.post("/api/backup/zip/sealed", json={"passphrase": PHRASE})
    assert r.status_code == 200
    assert ".ftbackup" in r.headers["content-disposition"] and r.headers["cache-control"] == "no-store"
    assert r.content.startswith(backup_crypt.MAGIC)
    assert b"TEST SHOP ONE" not in r.content and b"SQLite format" not in r.content and b"PK\x03\x04" not in r.content
    sealed = tmp_path / "b.ftbackup"
    sealed.write_bytes(r.content)
    plain = tmp_path / "b.zip"
    backup_crypt.open_sealed(sealed, plain, PHRASE)
    with zipfile.ZipFile(plain) as z:
        assert {"fintrack.db", "transactions.csv", "backup.json"} <= set(z.namelist())
        assert b"TEST SHOP ONE" in z.read("transactions.csv")


def test_a_weak_passphrase_is_refused_with_a_code(client: TestClient) -> None:
    r = client.post("/api/backup/zip/sealed", json={"passphrase": "short"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "bad_passphrase"
    assert client.post("/api/backup/zip/sealed", json={}).status_code == 422


def test_sealing_needs_a_session(anon: TestClient) -> None:
    assert anon.post("/api/backup/zip/sealed", json={"passphrase": PHRASE}).status_code == 401


def test_a_sealed_download_leaves_nothing_in_staging(client: TestClient, db: sqlite3.Connection) -> None:
    some_data(db)
    client.post("/api/backup/zip/sealed", json={"passphrase": PHRASE})
    assert list(config.STAGING_DIR.iterdir()) == []  # not the plain zip either


def test_the_tool_opens_a_sealed_backup(client: TestClient, db: sqlite3.Connection, tmp_path: Path,
                                        monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    some_data(db)
    sealed = tmp_path / "b.ftbackup"
    sealed.write_bytes(client.post("/api/backup/zip/sealed", json={"passphrase": PHRASE}).content)
    monkeypatch.setattr("getpass.getpass", lambda _: PHRASE)
    assert open_backup.main([str(sealed)]) == 0
    assert zipfile.is_zipfile(tmp_path / "b.zip")
    assert open_backup.main([str(sealed)]) == 2  # never overwrites
    monkeypatch.setattr("getpass.getpass", lambda _: "the wrong passphrase")
    assert open_backup.main([str(sealed), str(tmp_path / "other.zip")]) == 1
    assert not (tmp_path / "other.zip").exists() and "wrong" in capsys.readouterr().err


# erase all data

def counts(db: sqlite3.Connection) -> tuple[int, int, int]:
    return tuple(db.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in ("transaction", "import", "account"))  # type: ignore[return-value]


def erase(c: TestClient, password: str = PASSWORD, confirm: str = "erase") -> int:
    return c.post("/api/data/erase", json={"password": password, "confirm": confirm}).status_code


def test_erase_removes_every_row_file_and_copy_and_returns_to_first_run(
        client: TestClient, db: sqlite3.Connection, tmp_path: Path, capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "SETUP_CODE_REQUIRED", True)
    some_data(db)
    assert counts(db) == (1, 1, 1) and storage.names()
    copies = tmp_path / BACKUPS_DIRNAME
    copies.mkdir()
    mine = copies / "api.before-v3.2026-01-01_000000.db"
    other = copies / "another.before-v3.2026-01-01_000000.db"
    mine.write_bytes(b"old copy of the data")
    other.write_bytes(b"a different database's copy")
    capsys.readouterr()

    assert erase(client) == 204
    assert counts(db) == (0, 0, 0) and storage.names() == []
    assert db.execute("SELECT count(*) FROM party").fetchone()[0] == 1  # the self party a new database starts with
    assert db.execute("SELECT count(*) FROM app_auth").fetchone()[0] == 0
    assert not mine.exists() and other.exists()  # only this database's copies
    assert client.get("/api/auth/status").json() == {"password_set": False, "logged_in": False}
    assert "setup code" in capsys.readouterr().err  # first run again: a new code is shown
    assert client.get("/api/accounts").status_code == 401


def test_erase_needs_the_password_and_the_word(client: TestClient, db: sqlite3.Connection) -> None:
    some_data(db)
    assert erase(client, "not the password at all") == 403
    assert erase(client, confirm="yes") == 422
    assert counts(db) == (1, 1, 1) and storage.names()
    assert client.get("/api/auth/status").json()["logged_in"] is True


def test_wrong_passwords_to_erase_count_toward_the_login_wait(client: TestClient, db: sqlite3.Connection) -> None:
    some_data(db)
    codes = [erase(client, "wrong password number %d" % i) for i in range(config.LOGIN_FAILURES_BEFORE_WAIT + 2)]
    assert codes[-1] == 429 and counts(db) == (1, 1, 1)


def test_erase_needs_a_session(anon: TestClient) -> None:
    assert erase(anon) == 401


def test_the_file_holds_none_of_the_old_rows_after_an_erase(client: TestClient, db: sqlite3.Connection, tmp_path: Path) -> None:
    acc = savings(db)
    transactions.insert_import(db, add_import_record(acc), [NewTxn("2026-01-05", "debit", 1_000, 9_000, "UNIQUE-NARRATION-MARKER", None)])
    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    assert b"UNIQUE-NARRATION-MARKER" in (tmp_path / "api.db").read_bytes()
    assert erase(client) == 204
    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    assert b"UNIQUE-NARRATION-MARKER" not in (tmp_path / "api.db").read_bytes()
    assert not (tmp_path / "api.db-wal").exists() or b"UNIQUE-NARRATION-MARKER" not in (tmp_path / "api.db-wal").read_bytes()


def add_import_record(acc: int) -> transactions.NewImport:
    return transactions.NewImport(acc, "hdfc", "detected", 90, "b.xlsx", "b" * 64, "xlsx")


def test_a_set_up_app_after_an_erase_takes_a_new_password(client: TestClient, db: sqlite3.Connection) -> None:
    assert erase(client) == 204
    auth.open_setup(db)
    assert client.post("/api/auth/setup", json={"password": "a brand new password"}).status_code == 200


def test_erase_drops_the_previews_that_are_held(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    from tests.api.test_preview_service import run

    token = run(db, fx, "hdfc_statement.xlsx").token
    assert erase(client) == 204
    with pytest.raises(preview.PreviewExpired):
        preview.held(token)
