from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends

from app.repo.db import Connection, connect


def get_conn() -> Iterator[Connection]:
    """One database connection per request, closed afterwards."""
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


Conn = Annotated[Connection, Depends(get_conn)]
