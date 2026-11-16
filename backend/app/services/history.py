"""The import history, statement coverage and the stored original files."""

import shutil
from dataclasses import dataclass
from pathlib import Path

from app import coverage, storage
from app.coverage import Gap, Jump, Range
from app.repo import accounts, imports
from app.repo import backup as backup_repo
from app.repo.db import Connection
from app.services import backup


class HistoryError(Exception):
    """The message is shown to the user; `code` lets the UI react."""
    code = "import_not_found"


class ImportNotFound(HistoryError):
    code = "import_not_found"


class FileNotStored(HistoryError):
    code = "file_not_stored"


class ConfirmationRequired(HistoryError):
    code = "confirmation_required"


@dataclass(frozen=True)
class HistoryItem:
    id: int
    account_id: int
    account_name: str
    bank: str
    file_name: str
    file_type: str
    file_size: int | None
    period_from: str | None
    period_to: str | None
    rows_new: int
    rows_duplicate: int
    balance_check: str
    balance_breaks: int
    breaks_accepted: bool
    status: str
    created_at: str
    undone_at: str | None
    file_stored: bool  # kept, not deleted by the user, and still on disk
    file_deleted_at: str | None


@dataclass(frozen=True)
class AccountCoverage:
    account_id: int
    account_name: str
    bank: str | None
    imports: int  # active imports that have a period
    ranges: tuple[Range, ...]
    gaps: tuple[Gap, ...]
    jumps: tuple[Jump, ...]


@dataclass(frozen=True)
class FileDeleted:
    imports_marked: int  # imports of that file now shown as having no stored file
    file_removed: bool  # False when the file was already gone from the disk


def _stored(r: imports.ImportRecord) -> bool:
    return r.file_size is not None and r.file_deleted_at is None and storage.exists(r.file_hash)


def list_history(conn: Connection) -> list[HistoryItem]:
    return [HistoryItem(
        r.id, r.account_id, r.account_name, r.bank, r.file_name, r.file_type, r.file_size, r.period_from, r.period_to,
        r.rows_new, r.rows_duplicate, r.balance_check, r.balance_breaks, r.breaks_accepted, r.status, r.created_at,
        r.undone_at, _stored(r), r.file_deleted_at) for r in imports.list_imports(conn)]


def account_coverage(conn: Connection) -> list[AccountCoverage]:
    """Per account with at least one active, dated import: the ranges its statements cover, the gaps
    between them, and the places where a closing balance is not the next opening one."""
    inputs = imports.coverage_inputs(conn)
    out: list[AccountCoverage] = []
    for a in accounts.list_accounts(conn):
        mine = [i for i in inputs if i.account_id == a.id]
        if not mine:
            continue
        c = coverage.build([coverage.Span(i.import_id, i.period_from, i.period_to, i.opening_paise, i.closing_paise)
                            for i in mine])
        out.append(AccountCoverage(a.id, a.name, a.bank, len(mine), c.ranges, c.gaps, c.jumps))
    return out


def _stored_import(conn: Connection, import_id: int) -> imports.ImportRecord:
    r = imports.get_import(conn, import_id)
    if r is None:
        raise ImportNotFound("That import does not exist.")
    if r.file_size is None or r.file_deleted_at is not None:
        raise FileNotStored("The original file of this import is not stored.")
    return r


def stored_file(conn: Connection, import_id: int) -> tuple[imports.ImportRecord, Path]:
    """The import and the path of its original file, for a download."""
    r = _stored_import(conn, import_id)
    try:
        return r, storage.path_of(r.file_hash)
    except storage.FileMissing:
        raise FileNotStored("The original file of this import is no longer on disk.") from None


@storage.access()
def stage_file(conn: Connection, import_id: int) -> tuple[imports.ImportRecord, Path]:
    """A download keeps its copy if the originals are deleted before the response is sent."""
    record, source = stored_file(conn, import_id)
    work = backup.new_staging()
    dest = work / record.file_hash
    try:
        shutil.copyfile(source, dest)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise
    return record, dest


@storage.access()
def delete_file(conn: Connection, import_id: int, confirm: bool) -> FileDeleted:
    """Delete the stored original of this import, which is the file of every import with the same
    content. The imports and their rows stay."""
    if not confirm:
        raise ConfirmationRequired("Deleting the stored file cannot be undone. Confirm to delete it.")
    r = _stored_import(conn, import_id)
    removed = storage.delete(r.file_hash)  # the file first: a failure after it only leaves a record to correct
    return FileDeleted(imports.mark_file_deleted(conn, r.file_hash), removed)


@dataclass(frozen=True)
class FilesDeleted:
    files_removed: int
    failed_files: int


@storage.access()
def delete_files(conn: Connection, confirm: bool) -> FilesDeleted:
    """Delete originals, including orphans; keep failed files retryable and repair missing-file records."""
    if not confirm:
        raise ConfirmationRequired("Deleting stored statements cannot be undone. Confirm to delete them.")
    completed: list[str] = []
    removed = failed = 0
    for name in sorted(set(storage.names()) | set(backup_repo.stored_hashes(conn))):
        try:
            removed += storage.delete(name)
        except OSError:
            failed += 1
        else:
            completed.append(name)
    imports.mark_files_deleted(conn, completed)
    return FilesDeleted(removed, failed)
