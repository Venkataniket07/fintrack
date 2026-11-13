from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from app import config
from app.repo.db import Connection, connect
from app.services import auth


def get_conn() -> Iterator[Connection]:
    """One database connection per request, closed afterwards."""
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


Conn = Annotated[Connection, Depends(get_conn)]

MAX_IDS = 10_000  # rows named in one request (a person's link, a bulk apply or undo); a body of them stays well under 1 MB
MAX_OFFSET = 2**31  # a page offset past this is no page; other ids and numbers are caught by main.out_of_range


def cookie_name() -> str:
    return f"__Host-{config.SESSION_COOKIE}" if config.COOKIE_SECURE else config.SESSION_COOKIE


def session_token(request: Request) -> str | None:
    return request.cookies.get(cookie_name())


def session_key(request: Request) -> str:
    """Who is asking, for state held in memory per session. Only for routes behind `require_session`."""
    token = session_token(request)
    if token is None:
        raise HTTPException(status_code=401, detail="Log in to continue.")
    return auth.session_key(token)


Session = Annotated[str, Depends(session_key)]


def require_session(request: Request, conn: Conn) -> None:
    """Router-level guard: every /api route except health and the login routes needs a live session."""
    if not auth.session_valid(conn, session_token(request)):
        raise HTTPException(status_code=401, detail="Log in to continue.")
