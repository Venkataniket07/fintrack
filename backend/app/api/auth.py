from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app import config
from app.api.deps import Conn, cookie_name, require_session, session_token
from app.services import auth as service
from app.services import erase
from app.services import preview, preview_jobs
from app.services.auth import (AlreadySetUp, AuthError, BadNewPassword, BadSetupCode, LockedOut, NotSetUp, Status,
                              WrongPassword)

router = APIRouter(prefix="/api/auth", tags=["auth"])
# Under /api/settings, not /api/auth: the page reads a 401 under /api/auth as a wrong password, and here it is a
# session that ended. Included with the session guard, like the other settings.
recovery = APIRouter(prefix="/api/settings/recovery", tags=["auth"])
data = APIRouter(prefix="/api/data", tags=["auth"])  # guarded like the settings: it ends the session, so it sits beside the password routes


class StatusOut(BaseModel):
    password_set: bool
    logged_in: bool
    idle_seconds_left: int | None = None
    session_seconds_left: int | None = None
    idle_limit_seconds: int | None = None


Secret = Annotated[str, Field(max_length=1000)]  # a password or code; scrypt runs on whatever is sent


class PasswordIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: Secret


class SetupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: Secret
    code: Secret = ""


class UseRecoveryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Secret
    new: Secret


class ChangeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current: Secret
    new: Secret


class EraseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: Secret
    confirm: Literal["erase"]  # typed out, so a stray click or a replayed request cannot do it


class RecoveryOut(BaseModel):
    on: bool
    created_at: str | None


class RecoveryCodeOut(BaseModel):
    code: str


def _out(s: Status) -> StatusOut:
    return StatusOut(password_set=s.password_set, logged_in=s.logged_in, idle_seconds_left=s.idle_seconds_left,
                     session_seconds_left=s.session_seconds_left, idle_limit_seconds=s.idle_limit_seconds)


def _fresh(conn: Conn) -> StatusOut:
    """A session just started has all of both times left."""
    lim = service.limits(conn)
    return StatusOut(password_set=True, logged_in=True, idle_seconds_left=lim.idle_seconds,
                     session_seconds_left=lim.max_seconds, idle_limit_seconds=lim.idle_seconds)


def _http(e: AuthError, wrong_status: int = 401) -> HTTPException:
    if isinstance(e, LockedOut):
        return HTTPException(status_code=429, detail=str(e), headers={"Retry-After": str(e.wait_seconds)})
    if isinstance(e, WrongPassword):
        headers = {"Retry-After": str(e.wait_seconds)} if e.wait_seconds else None
        return HTTPException(status_code=wrong_status, detail=str(e), headers=headers)
    if isinstance(e, (NotSetUp, AlreadySetUp)):
        return HTTPException(status_code=409, detail=str(e))
    if isinstance(e, BadSetupCode):
        return HTTPException(status_code=403, detail=str(e))
    assert isinstance(e, BadNewPassword)
    return HTTPException(status_code=400, detail=str(e))


def _cookie_attrs() -> dict[str, Any]:
    """Behind https the name carries __Host-, which a browser accepts only with Secure and Path=/."""
    secure = config.COOKIE_SECURE
    return {"httponly": True, "samesite": "strict", "secure": secure, "path": "/" if secure else "/api"}


def _set_cookie(response: Response, token: str) -> None:
    # No Max-Age: the browser drops it on close; the server ends it on the session limits.
    response.set_cookie(cookie_name(), token, **_cookie_attrs())


@router.get("/status", response_model=StatusOut, response_model_exclude_none=True)
def get_status(request: Request, conn: Conn) -> StatusOut:
    return _out(service.status(conn, session_token(request)))


@router.post("/setup", response_model=StatusOut, response_model_exclude_none=True)
def setup(body: SetupIn, response: Response, conn: Conn) -> StatusOut:
    """First run only: set the app password and log in. Needs the code printed where the app was started."""
    try:
        _set_cookie(response, service.setup(conn, body.password, body.code))
    except AuthError as e:
        raise _http(e) from None  # from None: no traceback holds the request
    return _fresh(conn)


@router.post("/login", response_model=StatusOut, response_model_exclude_none=True)
def login(body: PasswordIn, response: Response, conn: Conn) -> StatusOut:
    try:
        _set_cookie(response, service.login(conn, body.password))
    except AuthError as e:
        raise _http(e) from None
    return _fresh(conn)


@router.post("/recovery/use", status_code=204)
def use_recovery(body: UseRecoveryIn, conn: Conn) -> Response:
    """For someone who cannot log in, so it has no session. Ends every session; log in with the new password."""
    try:
        service.use_recovery(conn, body.code, body.new)
    except AuthError as e:
        raise _http(e) from None
    preview.forget_all()
    preview_jobs.forget_all()
    return Response(status_code=204)


@router.post("/logout", status_code=204)
def logout(request: Request, conn: Conn) -> Response:
    token = session_token(request)
    if token is not None and service.session_valid(conn, token):  # a stranger's logout must not wipe the user's previews
        preview.forget_session(service.session_key(token))
        preview_jobs.forget_session(service.session_key(token))
    service.logout(conn, token)
    response = Response(status_code=204)
    response.delete_cookie(cookie_name(), **_cookie_attrs())
    return response


@router.post("/password", status_code=204, dependencies=[Depends(require_session)])
def change_password(body: ChangeIn, request: Request, conn: Conn) -> Response:
    """Needs the current password. Ends every other session; this one stays."""
    token = session_token(request)
    assert token is not None  # require_session ran
    try:
        service.change_password(conn, token, body.current, body.new)
    except AuthError as e:
        raise _http(e, wrong_status=403) from None  # a 401 here would send the UI to the login screen
    preview.forget_others(service.session_key(token))
    preview_jobs.forget_others(service.session_key(token))
    return Response(status_code=204)


@recovery.get("", response_model=RecoveryOut)
def get_recovery(conn: Conn) -> RecoveryOut:
    r = service.recovery(conn)
    return RecoveryOut(on=r.on, created_at=r.created_at)


@recovery.post("", response_model=RecoveryCodeOut)
def turn_on_recovery(body: PasswordIn, conn: Conn) -> RecoveryCodeOut:
    """Needs the password. The code is in this answer only; making one again replaces it."""
    try:
        return RecoveryCodeOut(code=service.turn_on_recovery(conn, body.password))
    except AuthError as e:
        raise _http(e, wrong_status=403) from None


@recovery.delete("", status_code=204)
def turn_off_recovery(conn: Conn) -> Response:
    service.turn_off_recovery(conn)
    return Response(status_code=204)


@data.post("/erase", status_code=204)
def erase_all(body: EraseIn, conn: Conn) -> Response:
    """Erase every row, stored statement and migration copy, after the password is given again. Ends every login: the
    app is as on a first run and needs the new setup code printed where it was started. Backups the user made stay."""
    try:
        erase.erase_all(conn, body.password)
    except AuthError as e:
        raise _http(e, wrong_status=403) from None  # a 401 here would send the UI to the login screen
    response = Response(status_code=204)
    response.delete_cookie(cookie_name(), **_cookie_attrs())
    return response
