"""A download is built under the app's staging folder, not the shared temp folder, and what a crash leaves
there is removed at startup. Invented data."""

import sqlite3
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.services import backup
from tests.api.test_backup_api import savings


@pytest.fixture
def staging(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path / "shared-temp"))  # the old home of a download
    (tmp_path / "shared-temp").mkdir()
    return config.STAGING_DIR


def test_a_download_is_built_in_the_staging_folder_and_leaves_it_empty(
        client: TestClient, db: sqlite3.Connection, staging: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    savings(db)
    seen: list[Path] = []
    real = backup.write_backup

    def watch(conn: sqlite3.Connection, dest: Path) -> backup.BackupSummary:
        seen.append(dest)
        return real(conn, dest)

    monkeypatch.setattr(backup, "write_backup", watch)
    assert client.get("/api/backup/zip").status_code == 200
    assert seen and staging in seen[0].parents
    assert list(staging.iterdir()) == []
    assert list((tmp_path / "shared-temp").iterdir()) == []


def test_new_staging_is_private_to_the_app_folder(staging: Path) -> None:
    work = backup.new_staging()
    assert work.parent == staging and work.is_dir()
    assert Path(tempfile.gettempdir()) not in work.parents


def test_startup_removes_what_a_crashed_download_left(staging: Path, monkeypatch: pytest.MonkeyPatch,
                                                       tmp_path: Path) -> None:
    monkeypatch.setattr(config, "DB_URL", f"sqlite:///{(tmp_path / 's.db').as_posix()}")
    old = backup.new_staging()
    (old / "fintrack-backup.zip").write_bytes(b"half a zip")
    (staging / "stray.part").write_bytes(b"x")
    with TestClient(app):
        pass
    assert list(staging.iterdir()) == []


def test_sweeping_a_missing_folder_is_nothing() -> None:
    assert backup.sweep_staging() == 0
