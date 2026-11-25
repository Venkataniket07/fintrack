import logging
import secrets
import sqlite3
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import config, process_lock, storage
from app.body_limit import BodyLimitMiddleware
from app.api import (
    accounts,
    auth,
    backup,
    categories,
    history,
    imports,
    jobs,
    parties,
    people,
    recurring,
    reports,
    rules,
    settings,
    transactions,
    transfers,
    ui,
    waiting,
)
from app.api.deps import require_session
from app.logs import AccessLogMiddleware
from app.entities import active_entities
from app.repo.db import connect, db_path, latest_version
from app.services import active_rules
from app.services import backup as backup_service
from app.services import auth as auth_service
from app.services import hooks
from app.services import jobs as jobs_service
from app.services import jobs_maintenance  # pyright: ignore[reportUnusedImport]  # registers the housekeeping handlers
from app.services import after_import
from app.services import rules_apply
from app.security_headers import SecurityHeadersMiddleware
from app.version import VERSION


log = logging.getLogger(__name__)
hooks.install()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    serving = process_lock.acquire(db_path(config.DB_URL))  # before the database is built: see process_lock
    try:
        conn = connect()  # build or check the database before serving, so a bad DB fails at startup
        try:
            auth_service.announce_setup(auth_service.open_setup(conn))
            after_import.resume_pending(conn)  # an import whose after-import steps a crash cut short
            rules_apply.recover(conn)  # a rules run a stop left running: failed, so it can be resumed
            active_rules.current(conn)  # the rules in force, read now: a bad categories.yaml (legacy, shadow) or a missing ruleset (db)
        finally:
            conn.close()
        active_entities()  # and a bad entities.yaml
        storage.sweep_partial()  # temp files of a write that a crash cut short
        backup_service.sweep_staging()  # and of a download that did
        jobs_service.start()  # the job workers, when a kind of job has a handler
        yield
    finally:
        jobs_service.stop()  # while the process lock is still held: a handler writes to the database
        serving.release()


def docs_urls(debug: bool) -> tuple[str | None, str | None]:
    """(Swagger page, schema). They list every route and field, so they are served only when FINTRACK_DEBUG=1."""
    return ("/api/docs", "/api/openapi.json") if debug else (None, None)


_docs_url, _openapi_url = docs_urls(config.DEBUG)
app = FastAPI(title="FinTrack", lifespan=lifespan, docs_url=_docs_url, redoc_url=None, openapi_url=_openapi_url)
app.add_middleware(BodyLimitMiddleware)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(config.ALLOWED_HOSTS))
app.add_middleware(SecurityHeadersMiddleware)  # last added is outermost: a refused host or a 413 carries the headers too
app.add_middleware(AccessLogMiddleware)

_guarded = [Depends(require_session)]  # every router but auth; a test walks the routes to check
app.include_router(auth.router)
app.include_router(accounts.router, dependencies=_guarded)
app.include_router(backup.router, dependencies=_guarded)
app.include_router(categories.router, dependencies=_guarded)
app.include_router(imports.router, dependencies=_guarded)
app.include_router(history.router, dependencies=_guarded)
app.include_router(transactions.router, dependencies=_guarded)
app.include_router(transfers.router, dependencies=_guarded)
app.include_router(reports.router, dependencies=_guarded)
app.include_router(people.router, dependencies=_guarded)
app.include_router(parties.router, dependencies=_guarded)
app.include_router(recurring.router, dependencies=_guarded)
app.include_router(rules.router, dependencies=_guarded)
app.include_router(jobs.router, dependencies=_guarded)
app.include_router(settings.router, dependencies=_guarded)
app.include_router(waiting.router, dependencies=_guarded)
app.include_router(auth.recovery, dependencies=_guarded)
app.include_router(auth.data, dependencies=_guarded)


_CODE_BY_STATUS = {
    400: "bad_request", 401: "unauthorized", 403: "forbidden", 404: "not_found", 405: "method_not_allowed",
    409: "conflict", 410: "gone", 413: "too_large", 422: "invalid_request", 429: "too_many_attempts",
}


def _field_errors(errors: list[dict[str, object]]) -> dict[str, object]:
    return {"code": "invalid_request", "message": "The request was not valid.", "errors": errors}


@app.exception_handler(StarletteHTTPException)
async def http_error(_: Request, e: StarletteHTTPException) -> JSONResponse:
    """Every refusal has `detail` = {"code", "message"}. A router that gave a code keeps it; a plain sentence is wrapped
    under a code for its status, and the headers it set (Retry-After on a lockout) go with it."""
    detail = e.detail
    if isinstance(detail, str):
        detail = {"code": _CODE_BY_STATUS.get(e.status_code, "server_error" if e.status_code >= 500 else "failed"),
                  "message": detail}
    elif isinstance(detail, list):
        detail = _field_errors(detail)
    return JSONResponse(status_code=e.status_code, headers=getattr(e, "headers", None), content={"detail": detail})


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, e: RequestValidationError) -> JSONResponse:
    """FastAPI's own 422 echoes the request body ("input"), which can hold the password."""
    errors = [{"loc": list(err["loc"]), "msg": err["msg"], "type": err["type"]} for err in e.errors()]
    return JSONResponse(status_code=422, content={"detail": _field_errors(errors)})


@app.exception_handler(OverflowError)
async def out_of_range(request: Request, e: OverflowError) -> JSONResponse:
    """A number too large for the database (SQLite holds 64 bits) is a bad request, not a server fault."""
    log.warning("%s %s: %s", request.method, request.url.path, e)
    return JSONResponse(status_code=422, content={"detail": {"code": "out_of_range", "message": "A number in the request is too large."}})


@app.exception_handler(sqlite3.OperationalError)
async def database_error(request: Request, e: sqlite3.OperationalError) -> JSONResponse:
    """Another writer held the lock for longer than `DB_BUSY_SECONDS`: try again. Any other database error is a fault."""
    if "locked" in str(e) or "busy" in str(e):
        log.warning("%s %s: %s", request.method, request.url.path, e)
        return JSONResponse(status_code=503, headers={"Retry-After": "2"}, content={"detail": {
            "code": "database_busy", "message": "FinTrack is busy with another change. Try again in a moment."}})
    return await unexpected_error(request, e)


@app.exception_handler(Exception)
async def unexpected_error(request: Request, e: Exception) -> JSONResponse:
    """Nothing about the fault goes to the client: a reference does, and the log has the traceback under it."""
    request_id = request.scope.get("request_id") or secrets.token_hex(6)
    log.error("request %s: %s %s failed", request_id, request.method, request.url.path, exc_info=e)
    return JSONResponse(status_code=500, headers={"X-Request-Id": request_id}, content={"detail": {
        "code": "internal_error", "message": f"Something went wrong. Reference {request_id}.", "request_id": request_id}})


@app.get("/api/health", response_model=None)
def health() -> JSONResponse | dict[str, object]:
    """Ok only if the database opens and answers; the UI shows "down" otherwise. Nothing of the fault is returned."""
    try:
        conn = connect()
        try:
            conn.execute("SELECT 1").fetchone()
            schema = conn.execute("PRAGMA user_version").fetchone()[0]
        finally:
            conn.close()
        if schema != latest_version():
            raise RuntimeError(f"database schema {schema}, app expects {latest_version()}")
    except Exception:
        log.exception("health check failed")
        return JSONResponse(status_code=503, content={"status": "unavailable"})
    return {"status": "ok", "schema": schema, "version": VERSION}


app.include_router(ui.router)  # last: its catch-all must not shadow a route above
