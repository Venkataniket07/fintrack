import shutil
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from app.api.deps import Conn
from app.services import history as service
from app.services import undo
from app.services.history import AccountCoverage, FileDeleted, HistoryError, HistoryItem
from app.services.undo import UndoPreview, UndoResult

router = APIRouter(prefix="/api/imports", tags=["imports"])

_STATUS = {"import_not_found": 404, "file_not_stored": 410, "confirmation_required": 400,
           "already_undone": 409, "confirmed_links": 409, "hand_edits": 409}
_MIME = {
    "pdf": "application/pdf",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "xls": "application/vnd.ms-excel",
    "csv": "text/csv",
}


def _http(e: HistoryError) -> HTTPException:
    return HTTPException(status_code=_STATUS[e.code], detail={"code": e.code, "message": str(e)})


@router.get("", response_model=list[HistoryItem])
def get_history(conn: Conn) -> list[HistoryItem]:
    """Every import, newest first, undone ones included."""
    return service.list_history(conn)


@router.get("/coverage", response_model=list[AccountCoverage])
def get_coverage(conn: Conn) -> list[AccountCoverage]:
    """Per account: the date ranges its statements cover, the gaps, and balances that do not carry over."""
    return service.account_coverage(conn)


@router.get("/{import_id}/file")
def download_file(import_id: int, conn: Conn) -> FileResponse:
    """The original statement file, as uploaded (an encrypted PDF stays encrypted)."""
    try:
        record, path = service.stage_file(conn, import_id)
    except HistoryError as e:
        raise _http(e) from None
    return FileResponse(path, media_type=_MIME[record.file_type], filename=record.file_name,
                        content_disposition_type="attachment", headers={"X-Content-Type-Options": "nosniff"},
                        background=BackgroundTask(shutil.rmtree, path.parent, ignore_errors=True))


@router.get("/{import_id}/undo-preview", response_model=UndoPreview)
def undo_preview(import_id: int, conn: Conn) -> UndoPreview:
    """What undoing this import would drop of your own choices: rows with a category, note or person you set,
    and transfer pairs you rejected. Changes nothing."""
    try:
        return undo.undo_preview(conn, import_id)
    except HistoryError as e:
        raise _http(e) from None


@router.post("/{import_id}/undo", response_model=UndoResult)
def undo_import(import_id: int, conn: Conn, unlink_transfers: Annotated[bool, Query()] = False,
                confirm_edits: Annotated[bool, Query()] = False) -> UndoResult:
    """Undo an import: its rows (unless another import carries them) and snapshots are removed, the record
    stays as undone and the stored file is kept. Refused while a removed row is in a confirmed transfer,
    unless `unlink_transfers=true`, which removes those links too. Refused with `hand_edits` while a removed row
    carries a category, note or person you set, or a rejected pair, unless `confirm_edits=true`."""
    try:
        return undo.undo(conn, import_id, unlink_transfers, confirm_edits)
    except HistoryError as e:
        raise _http(e) from None


@router.delete("/{import_id}/file", response_model=FileDeleted)
def delete_file(import_id: int, conn: Conn, confirm: Annotated[bool, Query()] = False) -> FileDeleted:
    """Delete the stored original of this import, and of every import of the same file. Rows are kept.
    Refused unless `confirm=true`."""
    try:
        return service.delete_file(conn, import_id, confirm)
    except HistoryError as e:
        raise _http(e) from None
