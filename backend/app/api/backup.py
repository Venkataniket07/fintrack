import shutil
from datetime import date
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.background import BackgroundTask

from app import backup_crypt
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
    work = service.new_staging()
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
    work = service.new_staging()
    name = f"fintrack-backup-{date.today().isoformat()}.zip"
    try:
        service.write_backup(conn, work / name)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise
    return _download(work, name, "application/zip")


class SealedIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    passphrase: Annotated[str, Field(max_length=backup_crypt.MAX_PASSPHRASE)]


@router.post("/zip/sealed")
def backup_sealed(body: SealedIn, conn: Conn) -> FileResponse:
    """The backup zip sealed with a passphrase, which is in the body and never in a URL. Open it with
    `python -m app.tools.open_backup`."""
    work = service.new_staging()
    name = f"fintrack-backup-{date.today().isoformat()}{backup_crypt.SUFFIX}"
    try:
        service.write_sealed_backup(conn, work / name, body.passphrase)
    except BaseException as e:
        shutil.rmtree(work, ignore_errors=True)
        if isinstance(e, backup_crypt.BadPassphrase):
            raise HTTPException(status_code=422, detail={"code": "bad_passphrase", "message": str(e)}) from None
        raise
    return _download(work, name, "application/octet-stream")


@router.get("/export.json")
def export_json(conn: Conn) -> FileResponse:
    """Every table with its ids as JSON, for moving the data. No password hash; no statement files."""
    work = service.new_staging()
    name = f"fintrack-export-{date.today().isoformat()}.json"
    try:
        service.write_json(conn, work / name)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise
    return _download(work, name, "application/json")
