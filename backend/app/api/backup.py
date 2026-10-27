import shutil
import tempfile
from datetime import date
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from app.api.deps import Conn
from app.services import backup as service

router = APIRouter(prefix="/api/backup", tags=["backup"])

_HEADERS = {"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"}


def _download(work: Path, name: str, media_type: str) -> FileResponse:
    """Send `work/name`, then remove the temporary folder holding it."""
    return FileResponse(work / name, media_type=media_type, filename=name, content_disposition_type="attachment",
                        headers=_HEADERS, background=BackgroundTask(shutil.rmtree, work, ignore_errors=True))


@router.get("/transactions.csv")
def transactions_csv(conn: Conn) -> FileResponse:
    """Every transaction as a CSV (rupees as plain numbers; confirmed transfers are marked, not removed)."""
    work = Path(tempfile.mkdtemp())
    name = f"fintrack-transactions-{date.today().isoformat()}.csv"
    try:
        service.write_csv(conn, work / name)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise
    return _download(work, name, "text/csv")


@router.get("/zip")
def backup_zip(conn: Conn) -> FileResponse:
    """The database, every stored statement file and the CSV in one zip."""
    work = Path(tempfile.mkdtemp())
    name = f"fintrack-backup-{date.today().isoformat()}.zip"
    try:
        service.write_backup(conn, work / name)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise
    return _download(work, name, "application/zip")


@router.get("/export.json")
def export_json(conn: Conn) -> FileResponse:
    """Every table with its ids as JSON, for moving the data. No password hash; no statement files."""
    work = Path(tempfile.mkdtemp())
    name = f"fintrack-export-{date.today().isoformat()}.json"
    try:
        service.write_json(conn, work / name)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise
    return _download(work, name, "application/json")
