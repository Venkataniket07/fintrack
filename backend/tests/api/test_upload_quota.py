"""Upload retention uses invented statements and a private directory."""

import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config, storage
from app.services import history, backup
from app.repo.db import connect
from tests.api.test_history_api import import_file, savings


@pytest.fixture(autouse=True)
def uploads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")


def test_quota_refusal_keeps_preview_and_database_unchanged(client: TestClient, db: sqlite3.Connection,
                                                         fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "MAX_STORED_UPLOAD_BYTES", 1)
    token = client.post('/api/imports/preview', files={'file': ('hdfc.csv', fx['hdfc.csv'])}).json()['token']
    body = {'token': token, 'new_account': {'kind': 'savings', 'name': 'Test'}}
    response = client.post('/api/imports/commit', json=body)
    assert response.status_code == 409
    assert response.json()['detail']['code'] == 'upload_quota_exceeded'
    assert db.execute('SELECT count(*) FROM "import"').fetchone()[0] == 0
    assert db.execute('SELECT count(*) FROM account').fetchone()[0] == 0
    assert storage.names() == []
    monkeypatch.setattr(config, "MAX_STORED_UPLOAD_BYTES", len(fx['hdfc.csv']))
    assert client.post('/api/imports/commit', json=body).status_code == 200


def test_delete_originals_preserves_rows_and_marks_history(client: TestClient, db: sqlite3.Connection,
                                                        fx: dict[str, bytes]) -> None:
    imported = import_file(client, fx, savings(db))
    before = db.execute('SELECT * FROM "transaction"').fetchall()
    usage = client.get('/api/settings/storage').json()
    assert usage['files'] == 1 and usage['used_bytes'] == len(fx['hdfc_statement.xlsx'])
    assert client.delete('/api/settings/storage').status_code == 400
    assert storage.names()
    response = client.delete('/api/settings/storage?confirm=true')
    assert response.status_code == 200 and response.json()['files_removed'] == 1
    assert response.json()['failed_files'] == 0
    assert db.execute('SELECT * FROM "transaction"').fetchall() == before
    item = client.get('/api/imports').json()[0]
    assert item['file_deleted_at'] and not item['file_stored']
    assert client.get(f"/api/imports/{imported['import_id']}/file").status_code == 410
    assert client.get('/api/settings/storage').json()['used_bytes'] == 0
    assert client.delete('/api/settings/storage?confirm=true').json()['files_removed'] == 0


def test_partial_delete_can_be_retried(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes],
                                     monkeypatch: pytest.MonkeyPatch) -> None:
    import_file(client, fx, savings(db))
    retained = storage.names()[0]
    storage.put(b'orphan')
    original = storage.delete

    def fail_one(name: str) -> bool:
        if name == retained:
            raise PermissionError('in use')
        return original(name)

    monkeypatch.setattr(storage, 'delete', fail_one)
    result = client.delete('/api/settings/storage?confirm=true').json()
    assert result['files_removed'] == 1 and result['failed_files'] == 1
    assert storage.names() == [retained]
    item = client.get('/api/imports').json()[0]
    assert item['file_stored'] and item['file_deleted_at'] is None
    monkeypatch.setattr(storage, 'delete', original)
    assert client.delete('/api/settings/storage?confirm=true').json()['failed_files'] == 0


def test_storage_requires_session(anon: TestClient) -> None:
    assert anon.get('/api/settings/storage').status_code == 401
    assert anon.delete('/api/settings/storage?confirm=true').status_code == 401


def test_download_copy_survives_deletion(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    imported = import_file(client, fx, savings(db))
    _, path = history.stage_file(db, imported['import_id'])
    history.delete_files(db, True)
    assert path.read_bytes() == fx['hdfc_statement.xlsx']


def test_backup_after_deletion_has_no_missing_originals(client: TestClient, db: sqlite3.Connection,
                                                       fx: dict[str, bytes], tmp_path: Path) -> None:
    import_file(client, fx, savings(db))
    history.delete_files(db, True)
    result = backup.write_backup(db, tmp_path / 'backup.zip')
    assert result.transactions > 0 and result.files == 0 and result.missing == ()


def test_missing_original_is_marked_deleted(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    import_file(client, fx, savings(db))
    storage.delete_all()
    result = client.delete('/api/settings/storage?confirm=true').json()
    assert result == {'files_removed': 0, 'failed_files': 0}
    assert client.get('/api/imports').json()[0]['file_deleted_at']


def test_delete_waits_for_backup_snapshot(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes],
                                        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import_file(client, fx, savings(db))
    copying = threading.Event()
    release = threading.Event()
    deleting = threading.Event()
    original = backup.repo.copy_database

    def copy(conn: sqlite3.Connection, dest: Path) -> None:
        copying.set()
        assert release.wait(5)
        original(conn, dest)

    def save() -> backup.BackupSummary:
        conn = connect()
        try:
            return backup.write_backup(conn, tmp_path / 'concurrent.zip')
        finally:
            conn.close()

    def delete() -> history.FilesDeleted:
        conn = connect()
        try:
            deleting.set()
            return history.delete_files(conn, True)
        finally:
            conn.close()

    monkeypatch.setattr(backup.repo, 'copy_database', copy)
    with ThreadPoolExecutor(max_workers=2) as pool:
        saved = pool.submit(save)
        try:
            assert copying.wait(5)
            deleted = pool.submit(delete)
            assert deleting.wait(5)
            assert not deleted.done()
        finally:
            release.set()
        assert saved.result(timeout=5).files == 1
        assert deleted.result(timeout=5).files_removed == 1
