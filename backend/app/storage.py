"""Original statement files on disk, one per sha256, under config.UPLOADS_DIR. No SQL here.

The name is the content hash, so the same bytes are stored once. A file is written to a temporary
name and renamed into place, so a reader never sees a partial file. Encrypted PDFs are stored as
uploaded; the password is never kept."""

import os
import re
import secrets
import threading
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from app import config
from app.dedupe import file_hash

_HASH = re.compile(r"[0-9a-f]{64}")
_lock = threading.RLock()
_PART = re.compile(r"[0-9a-f]{64}\.[0-9a-f]{8}\.part")  # the temp name put() writes


class FileMissing(Exception):
    pass


class QuotaExceeded(Exception):
    pass


@contextmanager
def access() -> Generator[None]:
    """One process owns the store. Hold this across file and database changes, always before a DB transaction."""
    with _lock:
        yield


@dataclass(frozen=True)
class Usage:
    used_bytes: int
    limit_bytes: int
    files: int


@access()
def usage() -> Usage:
    files = names()
    return Usage(sum(_path(name).stat().st_size for name in files), config.MAX_STORED_UPLOAD_BYTES, len(files))


@dataclass(frozen=True)
class Stored:
    file_hash: str
    created: bool  # False when a copy was already there, so a failed commit must not remove it


def _path(name: str) -> Path:
    # Only a sha256 hex name maps to a path, so nothing can point outside the directory.
    if not _HASH.fullmatch(name):
        raise ValueError("not a sha256 hex name")
    return config.UPLOADS_DIR / name


def exists(name: str) -> bool:
    return _path(name).is_file()


@access()
def put(data: bytes) -> Stored:
    digest = file_hash(data)
    path = _path(digest)
    if path.is_file():
        return Stored(digest, created=False)
    if usage().used_bytes + len(data) > config.MAX_STORED_UPLOAD_BYTES:
        raise QuotaExceeded()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{digest}.{secrets.token_hex(4)}.part")
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return Stored(digest, created=True)


def sweep_partial() -> int:
    """Remove temp files left by a write that was cut short (a crash between write and rename). Run at
    startup, when no write is in progress. Returns how many were removed."""
    if not config.UPLOADS_DIR.is_dir():
        return 0
    found = [p for p in config.UPLOADS_DIR.iterdir() if _PART.fullmatch(p.name) and p.is_file()]
    for p in found:
        p.unlink(missing_ok=True)
    return len(found)


def names() -> list[str]:
    """The names of the stored files, sorted. Temp files of an unfinished write and other files are not listed."""
    if not config.UPLOADS_DIR.is_dir():
        return []
    return sorted(p.name for p in config.UPLOADS_DIR.iterdir() if _HASH.fullmatch(p.name) and p.is_file())


def path_of(name: str) -> Path:
    path = _path(name)
    if not path.is_file():
        raise FileMissing(name)
    return path


@access()
def delete_all() -> int:
    """Remove every stored statement file, and any temp file of an unfinished write. Returns how many."""
    if not config.UPLOADS_DIR.is_dir():
        return 0
    found = [p for p in config.UPLOADS_DIR.iterdir() if (_HASH.fullmatch(p.name) or _PART.fullmatch(p.name)) and p.is_file()]
    for p in found:
        p.unlink(missing_ok=True)
    return len(found)


def read(name: str) -> bytes:
    return path_of(name).read_bytes()


@access()
def delete(name: str) -> bool:
    """True when a file was removed; a file already gone is not an error."""
    path = _path(name)
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    return True
