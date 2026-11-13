"""Headers the browser acts on, added to every answer, including the ones that other middleware produce.

Pure ASGI, like `body_limit`, so a streamed file is not buffered. A header a route already set is kept.
"""

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

API_POLICY = "default-src 'none'; frame-ancestors 'none'"  # JSON and files: nothing in them is ever a page


def page_policy(script_hashes: tuple[str, ...] = ()) -> str:
    """The UI's policy. Its own scripts and styles, same-origin requests, no framing, no plugins. The build
    inlines one small script, so that one is allowed by hash instead of allowing every inline script;
    `style-src` keeps 'unsafe-inline' because Angular adds component styles at run time."""
    scripts = " ".join(["'self'", *(f"'sha256-{h}'" for h in script_hashes)])
    return (
        f"default-src 'self'; script-src {scripts}; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
    )


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope["path"]
        is_api = path == "/api" or path.startswith("/api/")

        async def add(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("Referrer-Policy", "no-referrer")
                headers.setdefault("X-Frame-Options", "DENY")
                headers.setdefault("Content-Security-Policy", API_POLICY if is_api else page_policy())
                if is_api:
                    headers.setdefault("Cache-Control", "no-store")  # answers hold the user's money and must not sit in a cache
            await send(message)

        await self.app(scope, receive, add)
