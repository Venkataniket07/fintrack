from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from app import config, storage
from app.api.deps import Conn
from app.services import auth as service
from app.services.auth import BadLimits, Limits
from app.services import history

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("/storage", response_model=storage.Usage)
def get_storage() -> storage.Usage:
    return storage.usage()


@router.delete("/storage", response_model=history.FilesDeleted)
def delete_storage(conn: Conn, confirm: bool = False) -> history.FilesDeleted:
    try:
        return history.delete_files(conn, confirm)
    except history.ConfirmationRequired as e:
        raise HTTPException(status_code=400, detail={"code": e.code, "message": str(e)}) from None


class SessionLimitsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    idle_seconds: int
    max_seconds: int


class SessionLimitsOut(BaseModel):
    """The limits in force with what the page may offer, so the page holds no numbers of its own."""

    idle_seconds: int
    max_seconds: int
    idle_min: int
    idle_max: int
    max_min: int
    max_max: int
    idle_default: int
    max_default: int


def _out(lim: Limits) -> SessionLimitsOut:
    return SessionLimitsOut(
        idle_seconds=lim.idle_seconds, max_seconds=lim.max_seconds,
        idle_min=service.IDLE_BOUNDS[0], idle_max=service.IDLE_BOUNDS[1],
        max_min=service.MAX_BOUNDS[0], max_max=service.MAX_BOUNDS[1],
        idle_default=config.SESSION_IDLE_SECONDS, max_default=config.SESSION_MAX_SECONDS)


class PasswordOut(BaseModel):
    changed_at: str | None


@router.get("/password", response_model=PasswordOut)
def get_password(conn: Conn) -> PasswordOut:
    """When the password was last set or changed, for the Settings row. Never the password or its hash."""
    return PasswordOut(changed_at=service.password_changed_at(conn))


@router.get("/session", response_model=SessionLimitsOut)
def get_session_limits(conn: Conn) -> SessionLimitsOut:
    return _out(service.limits(conn))


@router.put("/session", response_model=SessionLimitsOut)
def put_session_limits(body: SessionLimitsIn, conn: Conn) -> SessionLimitsOut:
    """Applies to the logins that are open as well as to new ones."""
    try:
        return _out(service.set_limits(conn, body.idle_seconds, body.max_seconds))
    except BadLimits as e:
        raise HTTPException(status_code=400, detail=str(e)) from None
