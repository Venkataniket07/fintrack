from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile

from app import config
from app.api.deps import Conn
from app.parsers import PasswordRequired
from app.services import preview as service
from app.services.preview import Preview, PreviewError, RowsPage

router = APIRouter(prefix="/api/imports", tags=["imports"])

# Preview errors carry {"code", "message"} as `detail`, so the screen can ask for a password or a bank.
_STATUS = {
    "file_too_large": 413, "too_many_pages": 413, "too_many_rows": 413, "unsupported_file": 415,
    "password_required": 422, "encrypted_workbook": 422, "unreadable": 422, "no_transactions": 422,
    "unknown_bank": 400, "preview_expired": 410, "one_file": 400,
}


def _http(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=_STATUS[code], detail={"code": code, "message": message})


@router.post("/preview", response_model=Preview)
def preview_file(
    conn: Conn,
    file: Annotated[list[UploadFile], File()],
    password: Annotated[str | None, Form()] = None,
    bank: Annotated[str | None, Form()] = None,
) -> Preview:
    """Parse and check one statement. Writes nothing; the result is held in memory under its token.
    The password is used for this request only."""
    if len(file) != 1:
        raise _http("one_file", "Send one file at a time.")
    data = file[0].file.read(config.MAX_UPLOAD_BYTES + 1)  # one byte over is enough to refuse it
    try:
        return service.preview_file(conn, file[0].filename or "", data, password or None, bank)
    except PasswordRequired:
        raise _http("password_required", "This PDF is password protected, or the password is wrong.") from None
    except PreviewError as e:
        raise _http(e.code, str(e)) from None


@router.get("/preview/{token}/rows", response_model=RowsPage)
def get_preview_rows(
    token: str,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    flagged: bool = False,
) -> RowsPage:
    """A page of the parsed rows, oldest first; `flagged=true` keeps only rows with a check flag."""
    try:
        return service.preview_rows(token, offset, limit, flagged)
    except PreviewError as e:
        raise _http(e.code, str(e)) from None


@router.get("/preview/{token}", response_model=Preview)
def get_preview(token: str, conn: Conn, bank: str | None = None) -> Preview:
    """The held preview again, matched against the accounts as they are now, optionally for another bank."""
    try:
        return service.get_preview(conn, token, bank)
    except PreviewError as e:
        raise _http(e.code, str(e)) from None
