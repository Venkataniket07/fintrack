"""The steps after an import (payees, transfer suggestions, recurring payments) run here, on one background thread,
so the request that committed the import does not wait for them.

One import at a time, in the order they were committed: the steps read and write whole tables. The state is in
the database (`import.hooks_done_at`); the queue is only in memory, so a restart forgets it and `imports.finish_pending`
picks up whatever had not finished. A step that failed leaves the import for the next start as well.
"""

import logging
import threading
from collections import deque
from dataclasses import dataclass

from app.repo import imports as imports_repo
from app.repo.db import Connection, connect
from app.services import imports
from app.services.imports import CommitRequest, CommitResult
from app.services.preview import PreviewError

log = logging.getLogger(__name__)

# Tests switch this on to run the steps inside `start`, so a result can be checked straight after a commit.
INLINE = False

_lock = threading.Lock()
_queue: deque[int] = deque()
_current: int | None = None
_worker: threading.Thread | None = None
_idle = threading.Event()
_idle.set()


class UnknownImport(PreviewError):
    code = "import_not_found"


@dataclass(frozen=True)
class Steps:
    status: str  # running | done | failed


def commit(conn: Connection, req: CommitRequest, owner: str | None = None) -> CommitResult:
    """Import a held preview and queue its after-import steps. The result says `running`."""
    result = imports.commit(conn, req, owner, defer_steps=True)
    start(result.import_id)
    return result


def start(import_id: int) -> None:
    """Run the steps for this import, after any already waiting. An import that is already waiting is not queued twice."""
    if INLINE:
        _run(import_id)
        return
    global _worker
    with _lock:
        if import_id == _current or import_id in _queue:
            return
        _queue.append(import_id)
        _idle.clear()
        if _worker is None:
            _worker = threading.Thread(target=_loop, name="after-import", daemon=True)
            _worker.start()


def steps(conn: Connection, import_id: int) -> Steps:
    """Where the steps for an import stand. An undone import has none left to wait for."""
    state = imports_repo.hooks_state(conn, import_id)
    if state is None:
        raise UnknownImport("That import does not exist.")
    status, done = state
    if done or status != "active":
        return Steps("done")
    with _lock:
        waiting = import_id == _current or import_id in _queue
    return Steps("running" if waiting else "failed")


def wait_idle(timeout: float) -> bool:
    """Block until nothing is queued or running. For tests and shutdown; False when it timed out."""
    return _idle.wait(timeout)


def _loop() -> None:
    global _current, _worker
    while True:
        with _lock:
            if not _queue:
                _worker = None
                _idle.set()
                return
            _current = import_id = _queue.popleft()
        _run(import_id)
        with _lock:
            _current = None


def _run(import_id: int) -> None:
    """On a connection of its own. Nothing here may raise: the worker has other imports waiting."""
    try:
        conn = connect()
        try:
            if import_id in imports_repo.awaiting_hooks(conn):  # undone, or finished by someone else, since it was queued
                imports.run_hooks(conn, import_id)
        finally:
            conn.close()
    except Exception:
        log.exception("the steps after import %s could not run", import_id)
