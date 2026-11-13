"""A request body past its limit is refused before any route or parser reads it.

Pure ASGI, so it can stop a body that has no declared length: the bytes are counted as they arrive. FastAPI reads a
declared body before it checks the session, so without this an unauthenticated client could make the server spool
any size to disk.
"""

import json

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import config

UPLOAD_PATH = "/api/imports/preview"
_FRAMING = 1024 * 1024  # the multipart boundaries and form fields around the file


def limit_for(path: str) -> int:
    return config.MAX_UPLOAD_BYTES + _FRAMING if path == UPLOAD_PATH else config.MAX_BODY_BYTES


def _refusal(path: str) -> tuple[int, bytes]:
    if path == UPLOAD_PATH:
        code, message = "file_too_large", f"This file is larger than {config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB."
    else:
        code, message = "body_too_large", "This request is too large."
    return 413, json.dumps({"detail": {"code": code, "message": message}}).encode()


def _declared_length(scope: Scope) -> int | None:
    for name, value in scope["headers"]:
        if name == b"content-length":
            try:
                return int(value)
            except ValueError:
                return None
    return None


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            await self.app(scope, receive, send)
            return
        limit = limit_for(scope["path"])
        declared = _declared_length(scope)
        if declared is not None and declared > limit:
            await self._refuse(scope["path"], send)
            return

        seen = 0
        exceeded = False
        started = False

        async def counted() -> Message:
            nonlocal seen, exceeded
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > limit:
                    exceeded = True
                    return {"type": "http.disconnect"}  # the reader stops; the answer is sent below
            return message

        async def guarded(message: Message) -> None:
            nonlocal started
            if exceeded:
                return  # whatever the route made of the cut-off body is replaced by the 413
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, counted, guarded)
        except Exception:
            if not exceeded or started:
                raise
        if exceeded and not started:
            await self._refuse(scope["path"], send)

    @staticmethod
    async def _refuse(path: str, send: Send) -> None:
        status, body = _refusal(path)
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})
