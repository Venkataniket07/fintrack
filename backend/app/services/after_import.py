"""The steps after an import (payees, transfer suggestions, recurring payments) run in the background, so the request that
committed the import does not wait for them. Who runs them is the `jobs_after_import` flag (`jobs_mode`): `thread`, one
background thread; or `jobs`, a job of kind `import.after` in the job queue.

One import at a time, in the order they were committed: the steps read and write whole tables. The state is in
the database (`import.hooks_done_at`). The thread's queue is only in memory, so a restart forgets it and `resume_pending`
picks up whatever had not finished; a step that failed leaves the import for the next start as well. A job is in the
database, so it survives a restart by itself, is retried with a wait when a step fails, and carries on after the last
step that finished.
"""

import logging
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from app.repo import imports as imports_repo
from app.repo import jobs as jobs_repo
from app.repo.db import Connection, connect
from app.services import imports, jobs, jobs_mode
from app.services.jobs import Context, RetryableError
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


JOB_TYPE = "import.after"


def job_key(import_id: int) -> str:
    return f"{JOB_TYPE}:{import_id}"


def commit(conn: Connection, req: CommitRequest, owner: str | None = None) -> CommitResult:
    """Import a held preview and queue its after-import steps. The result says `running`."""
    result = imports.commit(conn, req, owner, defer_steps=True)
    start(result.import_id, conn)
    return result


def start(import_id: int, conn: Connection | None = None) -> None:
    """Run the steps for this import, after any already waiting. An import that is already waiting is not queued twice.
    With the `jobs` flag the steps are a job, which needs the connection to add it to the queue."""
    if INLINE:
        _run(import_id)
        return
    if conn is not None and jobs_mode.mode(conn) == "jobs":
        jobs.enqueue(conn, JOB_TYPE, {"import_id": import_id}, key=job_key(import_id))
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
    waiting = waiting or jobs_repo.active_by_key(conn, job_key(import_id)) is not None
    return Steps("running" if waiting else "failed")


def resume_pending(conn: Connection) -> int:
    """At startup: take up each import whose steps did not finish. With the thread they run now, one after the other;
    with the job queue a job is added for each (one already waiting is kept), so startup does not wait for them.
    Returns how many imports it took up."""
    if jobs_mode.mode(conn) != "jobs":
        return imports.finish_pending(conn)
    pending = imports_repo.awaiting_hooks(conn)
    for import_id in pending:
        jobs.enqueue(conn, JOB_TYPE, {"import_id": import_id}, key=job_key(import_id))
    return len(pending)


def wait_idle(timeout: float) -> bool:
    """Block until the thread has nothing queued or running (a job is not counted). For tests and shutdown; False when it
    timed out."""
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


def _steps(ctx: Context, hooks: list[Callable[[Connection, int], bool]], import_id: int) -> None:
    """Run each step in its own transaction with the lease check and save its name after it, so a retry runs only the
    steps that did not finish. Every step is tried even if an earlier one failed, as on the thread; if any failed, raise
    RetryableError."""
    done: list[object] = list(ctx.checkpoint.get("done") or [])  # type: ignore[call-overload]
    failed = False
    for n, hook in enumerate(hooks):
        name = f"{n}:{getattr(hook, '__qualname__', 'step')}"  # the position too: two steps may share a name
        if name in done:
            continue
        ctx.check()
        with ctx.transaction():
            if hook(ctx.conn, import_id):
                done.append(name)
                ctx.save({"done": done})
            else:
                failed = True
    if failed:
        raise RetryableError("a step after the import did not finish")


@jobs.register(JOB_TYPE)
def run_job(ctx: Context) -> None:
    """The steps for one import (see `_steps`). When all have finished, the import is recorded as finished in a last
    transaction of its own."""
    import_id = int(str(ctx.payload["import_id"]))
    if import_id not in imports_repo.awaiting_hooks(ctx.conn):  # undone, or finished by someone else, since it was queued
        return
    _steps(ctx, imports.POST_IMPORT_HOOKS, import_id)
    with ctx.transaction():
        imports_repo.mark_hooks_done(ctx.conn, import_id)


UNDO_JOB_TYPE = "import.undo_hooks"


def after_undo(conn: Connection, import_id: int) -> None:
    """The steps after an undo. With the `jobs` flag they are a job (the undo has already committed, so the request does
    not wait for them and a stop does not lose them); otherwise they run here, and an exception from one is not caught
    and does not reverse the undo."""
    if not INLINE and jobs_mode.mode(conn) == "jobs":
        jobs.enqueue(conn, UNDO_JOB_TYPE, {"import_id": import_id}, key=f"{UNDO_JOB_TYPE}:{import_id}")
        return
    for hook in imports.POST_UNDO_HOOKS:
        hook(conn, import_id)


@jobs.register(UNDO_JOB_TYPE)
def run_undo_job(ctx: Context) -> None:
    """The steps after the undo of one import, each of them a chunk (see `_steps`). They find the rows gone and work
    from what is left, so nothing is checked first and running them again is safe."""
    _steps(ctx, imports.POST_UNDO_HOOKS, int(str(ctx.payload["import_id"])))
