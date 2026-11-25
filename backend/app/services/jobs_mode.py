"""Who runs the steps after an import: the flag that stages the move from the thread in `after_import` to the job queue."""

from app import config
from app.repo import settings
from app.repo.db import Connection

KEY = "jobs_after_import"
MODES = ("thread", "jobs")  # the integer saved for each is its position here


def mode(conn: Connection) -> str:
    """The environment's choice if there is one, else the saved one; thread when neither is set or the saved number is
    not one this version knows."""
    if config.JOBS_AFTER_IMPORT is not None:
        return config.JOBS_AFTER_IMPORT
    saved = settings.get_all(conn).get(KEY, 0)
    return MODES[saved] if 0 <= saved < len(MODES) else "thread"


def set_mode(conn: Connection, to: str) -> None:
    if to not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)}")
    settings.set_many(conn, {KEY: MODES.index(to)})
