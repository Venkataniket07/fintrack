"""The statement file store: one file per sha256 under the uploads directory.
All data is invented."""

import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app import config, storage

DATA = b"%PDF-1.4 invented statement bytes"
HASH = hashlib.sha256(DATA).hexdigest()


@pytest.fixture(autouse=True)
def uploads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    d = tmp_path / "uploads"
    monkeypatch.setattr(config, "UPLOADS_DIR", d)
    return d


def test_the_stored_file_is_named_by_its_sha256(uploads: Path) -> None:
    assert storage.put(DATA) == storage.Stored(HASH, created=True)
    path = uploads / HASH
    assert path.read_bytes() == DATA and hashlib.sha256(path.read_bytes()).hexdigest() == path.name
    assert [p.name for p in uploads.iterdir()] == [HASH]  # no temp file left behind


def test_the_directory_is_created_on_first_use(uploads: Path) -> None:
    assert not uploads.exists()
    storage.put(DATA)
    assert uploads.is_dir()


def test_storing_the_same_bytes_twice_writes_once(uploads: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    storage.put(DATA)
    before = (uploads / HASH).stat().st_mtime_ns
    writes: list[str] = []
    real_replace = os.replace
    monkeypatch.setattr(os, "replace", lambda a, b: (writes.append(str(b)), real_replace(a, b))[1])
    assert storage.put(DATA) == storage.Stored(HASH, created=False)
    assert writes == [] and (uploads / HASH).stat().st_mtime_ns == before
    assert [p.name for p in uploads.iterdir()] == [HASH]


def test_an_interrupted_write_leaves_no_file(uploads: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        raise OSError("disk went away")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        storage.put(DATA)
    assert list(uploads.iterdir()) == []
    assert not storage.exists(HASH)


def test_a_failure_while_writing_leaves_no_file(uploads: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(fd: int) -> None:
        raise OSError("flush failed")

    monkeypatch.setattr(os, "fsync", boom)
    with pytest.raises(OSError):
        storage.put(DATA)
    assert list(uploads.iterdir()) == []


def test_read_and_exists() -> None:
    assert not storage.exists(HASH)
    storage.put(DATA)
    assert storage.exists(HASH) and storage.read(HASH) == DATA


def test_read_of_a_missing_file_is_an_error() -> None:
    with pytest.raises(storage.FileMissing):
        storage.read(HASH)


def test_path_of_gives_the_file_for_a_download(uploads: Path) -> None:
    storage.put(DATA)
    assert storage.path_of(HASH) == uploads / HASH
    with pytest.raises(storage.FileMissing):
        storage.path_of("0" * 64)


def test_delete_removes_the_file_and_says_so(uploads: Path) -> None:
    storage.put(DATA)
    assert storage.delete(HASH) is True
    assert not (uploads / HASH).exists()
    assert storage.delete(HASH) is False  # already gone is not an error


@pytest.mark.parametrize("bad", ["", "abc", "../" + HASH, HASH + "/..", HASH.upper(), HASH[:-1], HASH + "0", "..\\x" * 8])
def test_only_a_sha256_hex_name_is_accepted(bad: str) -> None:
    for call in (storage.exists, storage.read, storage.delete, storage.path_of):
        with pytest.raises(ValueError):
            call(bad)


def test_other_files_in_the_directory_are_left_alone(uploads: Path) -> None:
    uploads.mkdir()
    (uploads / "notes.txt").write_text("keep")
    storage.put(DATA)
    storage.delete(HASH)
    assert (uploads / "notes.txt").read_text() == "keep"


PART = f"{HASH}.0a1b2c3d.part"


def test_sweep_removes_only_unfinished_writes(uploads: Path) -> None:
    storage.put(DATA)
    (uploads / PART).write_bytes(b"half")
    (uploads / "notes.txt").write_text("keep")
    (uploads / "other.part").write_text("not ours")  # not named like a temp file of ours
    assert storage.sweep_partial() == 1
    assert sorted(p.name for p in uploads.iterdir()) == sorted([HASH, "notes.txt", "other.part"])
    assert storage.read(HASH) == DATA


def test_sweep_without_a_directory_does_nothing(uploads: Path) -> None:
    assert not uploads.exists()
    assert storage.sweep_partial() == 0 and not uploads.exists()


def test_sweep_of_a_clean_directory_removes_nothing(uploads: Path) -> None:
    storage.put(DATA)
    assert storage.sweep_partial() == 0 and storage.exists(HASH)


def test_names_lists_the_stored_files_only(uploads: Path) -> None:
    assert storage.names() == []  # no directory yet
    storage.put(DATA)
    other = storage.put(b"second invented file").file_hash
    (uploads / PART).write_bytes(b"half")  # an unfinished write is not a stored file
    (uploads / "notes.txt").write_text("not ours")
    assert storage.names() == sorted([HASH, other])


def test_quota_counts_unique_bytes_and_allows_existing_files(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "MAX_STORED_UPLOAD_BYTES", len(DATA))
    storage.put(DATA)
    assert not storage.put(DATA).created
    with pytest.raises(storage.QuotaExceeded):
        storage.put(b'new')
    monkeypatch.setattr(config, "MAX_STORED_UPLOAD_BYTES", 1)
    assert not storage.put(DATA).created
    storage.delete(HASH)
    assert storage.put(b'x').created


def test_concurrent_writes_cannot_exceed_quota(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "MAX_STORED_UPLOAD_BYTES", 10)

    def put(n: int) -> bool:
        try:
            return storage.put(bytes([n]) * 10).created
        except storage.QuotaExceeded:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(put, range(8))) == 1
    assert storage.usage().used_bytes == 10
