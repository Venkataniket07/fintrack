"""Log setup and the access line.

uvicorn's own access log prints the whole request target, query string included, and a search is typed text from
the user's statements (`?q=...`). So it is switched off (`app/__main__.py`) and this middleware writes the line
instead: method, path, status, time and a request id, never the query. The id goes back in `X-Request-Id`, and a
500 quotes the same id, so a fault the user reports can be found in the file. Every line the request causes, from a
service or a repo, carries the id too (`request_id_var`), so a failed step can be tied to the request that started it.
"""

import logging
import os
import re
import secrets
import time
from contextvars import ContextVar
from logging.handlers import RotatingFileHandler
from pathlib import Path

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import config

FORMAT = "%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s"
FILE_NAME = "fintrack.log"
_MAX_BYTES, _KEPT = 1024 * 1024, 3  # 4 MB at most, so a log never grows without bound
_OURS = "_fintrack_handler"
access = logging.getLogger("app.access")
_TOKEN_SEGMENT = re.compile(r"(/preview/)[^/]+")  # a preview token buys a commit: it is not written down
# The id of the request being served; "-" outside one. A route that runs in the thread pool sees it too, because the
# pool is handed a copy of the context; a thread a request starts for itself does not.
request_id_var: ContextVar[str] = ContextVar("request_id", default="-")


class _AddRequestId(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


def level_from(text: str | None) -> int:
    return logging.getLevelNamesMapping().get((text or "").strip().upper(), logging.INFO)


def configure(directory: Path | None = None, level: str | None = None) -> None:
    """Handlers on the `app` logger: the console and a rotating file. Called once, by `python -m app`; a second call
    replaces what the first added. A folder that cannot be written costs the file, not the start."""
    root = logging.getLogger("app")
    for h in [h for h in root.handlers if getattr(h, _OURS, False)]:
        root.removeHandler(h)
        h.close()
    root.setLevel(level_from(level if level is not None else os.environ.get("FINTRACK_LOG_LEVEL")))
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    folder = directory if directory is not None else config.LOG_DIR
    try:
        folder.mkdir(parents=True, exist_ok=True)
        handlers.append(RotatingFileHandler(folder / FILE_NAME, maxBytes=_MAX_BYTES, backupCount=_KEPT, encoding="utf-8"))
    except OSError as e:
        logging.getLogger(__name__).warning("no log file in %s: %s", folder, e)
    for h in handlers:
        h.setFormatter(logging.Formatter(FORMAT))
        h.addFilter(_AddRequestId())
        setattr(h, _OURS, True)
        root.addHandler(h)


class AccessLogMiddleware:
    """Pure ASGI. Outermost, so a refused host, a 413 and a 500 are all on a line."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if scope["type"] != "http" or not (path == "/api" or path.startswith("/api/")):
            await self.app(scope, receive, send)  # the UI's files are not worth a line each
            return
        request_id = scope["request_id"] = secrets.token_hex(6)
        bound = request_id_var.set(request_id)
        status = 500  # what the client gets if the app raises before it answers
        started = time.perf_counter()

        async def add(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["X-Request-Id"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, add)
        finally:
            level = logging.DEBUG if path == "/api/health" else logging.INFO  # the UI polls it
            access.log(level, "%s %s %d %dms %s", scope["method"], _TOKEN_SEGMENT.sub(r"\1{token}", path), status,
                       (time.perf_counter() - started) * 1000, request_id)
            request_id_var.reset(bound)
