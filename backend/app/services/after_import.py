"""The steps after an import (payees, transfer suggestions, recurring payments) run in the background, so the request that
committed the import does not wait for them. They are a job of kind `import.after` in the job queue, and the steps after
an undo one of kind `import.undo_hooks`.

The state is in the database (`import.hooks_done_at`), so a job survives a restart by itself, is retried with a wait when a
step fails, and carries on after the last step that finished. At startup `resume_pending` adds a job for each import
whose steps did not finish.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass

from app.repo import imports as imports_repo
from app.repo import jobs as jobs_repo
from app.repo.db import Connection, connect
from app.services import imports, jobs
from app.services.jobs import Context, RetryableError
from app.services.imports import CommitRequest, CommitResult
from app.services.preview import PreviewError

log = logging.getLogger(__name__)

# Tests switch this on to run the steps inside `start`, so a result can be checked straight after a commit.
INLINE = False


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
    start(conn, result.import_id)
    return result


def start(conn: Connection, import_id: int) -> None:
    """Add a job for the steps of this import; one already waiting for it is kept."""
    if INLINE:
        _run(import_id)
        return
    jobs.enqueue(conn, JOB_TYPE, {"import_id": import_id}, key=job_key(import_id))


def steps(conn: Connection, import_id: int) -> Steps:
    """Where the steps for an import stand. An undone import has none left to wait for."""
    state = imports_repo.hooks_state(conn, import_id)
    if state is None:
        raise UnknownImport("That import does not exist.")
    status, done = state
    if done or status != "active":
        return Steps("done")
    waiting = jobs_repo.active_by_key(conn, job_key(import_id)) is not None
    return Steps("running" if waiting else "failed")


def resume_pending(conn: Connection) -> int:
    """At startup: add a job for each import whose steps did not finish (one already waiting is kept), so startup does not
    wait for them. Returns how many imports it took up."""
    pending = imports_repo.awaiting_hooks(conn)
    for import_id in pending:
        jobs.enqueue(conn, JOB_TYPE, {"import_id": import_id}, key=job_key(import_id))
    return len(pending)


def _run(import_id: int) -> None:
    """The test switch: the steps in the request, on a connection of their own. Nothing here may raise."""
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
    steps that did not finish. Every step is tried even if an earlier one failed; if any failed, raise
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
    """The steps after an undo are a job: the undo has already committed, so the request does not wait for them and a stop
    does not lose them. The test switch runs them here instead, and an exception from one is not caught and does not
    reverse the undo."""
    if INLINE:
        for hook in imports.POST_UNDO_HOOKS:
            hook(conn, import_id)
        return
    jobs.enqueue(conn, UNDO_JOB_TYPE, {"import_id": import_id}, key=f"{UNDO_JOB_TYPE}:{import_id}")


@jobs.register(UNDO_JOB_TYPE)
def run_undo_job(ctx: Context) -> None:
    """The steps after the undo of one import, each of them a chunk (see `_steps`). They find the rows gone and work
    from what is left, so nothing is checked first and running them again is safe."""
    _steps(ctx, imports.POST_UNDO_HOOKS, int(str(ctx.payload["import_id"])))
