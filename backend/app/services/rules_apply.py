"""Moving the stored rows onto a ruleset: preview, apply, resume, undo, and recovery of a run a stop cut short.

A preview (`dry_run`) evaluates a ruleset over every row and stores what it would change. An apply follows one preview:
it activates the ruleset if it is a draft and walks the rows by id in chunks. Each chunk reads, evaluates and writes the
category changes, the change log and the cursor together. A row is changed only if it still holds what the preview saw
and the rules still say what the preview said; anything else is skipped and counted. An undo reverses an apply's log
the same way. With the `jobs_rules_apply` flag at `request` all of it runs in the caller's thread; at `jobs` the request
only starts the run (activates the draft, makes the run) and a job of kind `rules.run` walks the chunks, so a request does
not wait for them. The run's own state and cursor stay what says where it stands: a job picks the run up where its cursor
is, so a stop, a crash or a retry loses nothing, and a failed or cancelled run is resumed by the person as before.

A row set by hand is never changed (the SQL write refuses it as well). Money is never touched: only the category and its
source are written. The log keeps keys, ids and counts, never a narration, an amount or a name."""

import json
import logging
import sqlite3
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from app import config
from app.narration import parse
from app.repo import jobs as jobs_repo
from app.repo import rules as repo
from app.repo import settings
from app.repo.db import Connection, transaction
from app.repo.jobs import LeaseLost
from app.repo.transactions import RuleMove, Transaction, count_after, move_rule_categories, transactions_after
from app.repo.transfers import confirmed_leg_ids
from app.rules.engine import Decision, Engine, compile_rules
from app.rules.facts import Facts, build_facts
from app.services import jobs, jobs_mode
from app.services import rules as svc
from app.services.jobs import Cancelled, Context, PermanentError, Stopped
from app.services.rules import RuleError, mapped

log = logging.getLogger(__name__)

CHUNK_KEY = "rules_apply_chunk"
MAX_CHUNK = 10_000
PREVIEW_TTL_SECONDS = 30 * 60
MAX_PREVIEW_ROWS = 50_000  # proposals kept row by row; above it a preview keeps counts only. Not measured.
KEEP_RUNS = 20  # runs whose change log is kept, newest first
_ATTEMPTS = 3  # tries of one chunk when the database is busy
_TOP = 20  # moves a preview names, most common first
_UNFINISHED = ("pending", "running", "failed", "cancelled")
JOB_TYPE = "rules.run"
_JOB_SIGNALS = (LeaseLost, Cancelled, Stopped)  # what a job's check raises: not a failure of the run


def job_key(run_id: int) -> str:
    return f"{JOB_TYPE}:{run_id}"


@dataclass(frozen=True)
class Preview:
    run: repo.Run
    changed: int  # rows the draft would change
    skipped_manual: int  # rows set by hand that the draft would have categorised differently
    aggregate_only: bool  # too many to keep row by row: an apply re-evaluates and holds the totals to these
    moves: tuple[tuple[str, str, int], ...]  # (category now, category then, rows), most common first; "none" for no category
    unknown_key_rows: int  # stored rows whose category the draft does not have


@dataclass(frozen=True)
class Outcome:
    run: repo.Run
    applied: int  # rows changed (for an undo, rows put back)
    skipped_manual: int
    stale: int  # rows that changed since the preview (for an undo, conflicts: rows changed since the apply)
    new_rows: int  # rows added after the preview, which an apply leaves to the rules they were imported under


def chunk_size(conn: Connection) -> int:
    saved = settings.get_all(conn).get(CHUNK_KEY, config.RULES_APPLY_CHUNK)
    return max(1, min(saved, MAX_CHUNK))


def _now() -> datetime:
    return datetime.now(UTC)


def _summary(run: repo.Run) -> dict[str, Any]:
    return json.loads(run.summary_json) if run.summary_json else {}


def _facts(t: Transaction) -> Facts:
    return build_facts(parse(t.narration), t.direction, t.amount_paise, t.account_id, t.txn_date)


def _decide(engine: Engine, t: Transaction, legs: set[int]) -> tuple[Decision | None, bool]:
    """(the change the rules would make, whether this is a row set by hand that they would have categorised differently)."""
    facts = _facts(t)
    if t.category_source == "manual":
        return None, engine.classify(facts).key != t.category_key
    return engine.propose(facts, t.category_key, t.category_source, confirmed_transfer=t.id in legs), False


def _change(t: Transaction, d: Decision, rule_ids: dict[str, int]) -> repo.Change:
    return repo.Change(t.id, t.category_key, t.category_source, d.key, d.source,
                       rule_ids[d.rule] if d.rule is not None else None, d.via)


def _why(e: Exception) -> str:
    """What is kept of a failure: its kind, never its text, which could hold a narration."""
    return "database is locked" if _busy(e) else type(e).__name__


def _busy(e: Exception) -> bool:
    return isinstance(e, sqlite3.OperationalError) and ("locked" in str(e) or "busy" in str(e).lower())


@contextmanager
def _tx(conn: Connection, ctx: Context | None) -> Iterator[None]:
    """A transaction; inside a job, the job's own, which checks the lease first so a worker that lost it writes nothing."""
    with (ctx.transaction() if ctx else transaction(conn)):
        yield


def _drive(conn: Connection, run_id: int, step: Callable[[], str], ctx: Context | None = None) -> str:
    """Call `step` (one chunk) until it says "done". A chunk that meets a busy database is tried again; any other failure
    marks the run failed, keeping what earlier chunks wrote, and says so. Returns "done", or "stopped" when the run was
    cancelled meanwhile. In a job, the job is checked between chunks, and what that raises (a cancel, a shutdown, a lost
    lease) goes on up to the worker: the run stays as it is, running, for the job to carry on or for a person to resume."""
    tries = 0
    while True:
        if ctx is not None:
            ctx.check()
        try:
            if step() == "done":
                return "done"
            tries = 0
        except Exception as e:
            if isinstance(e, _JOB_SIGNALS):
                raise
            if _busy(e) and (tries := tries + 1) < _ATTEMPTS:
                continue
            run = repo.get_run(conn, run_id)
            if isinstance(e, repo.BadRunState) and run is not None and run.state == "cancelled":
                return "stopped"
            _fail(conn, run, run_id, e)


def _fail(conn: Connection, run: repo.Run | None, run_id: int, e: Exception) -> None:
    why = _why(e)
    if run is not None and run.state in ("pending", "running"):
        run = repo.transition(conn, run_id, "failed", error=why)
    seen = run.rows_seen if run is not None else 0
    log.warning("rules run %s stopped after %s rows: %s", run_id, seen, why)
    if run is not None and run.kind == "dry_run":
        raise RuleError("run_failed", f"The preview stopped after {seen} rows ({why}). Run it again.") from None
    raise RuleError("run_failed", f"Run {run_id} stopped after {seen} rows ({why}). Resume it, or undo what it did.") from None


# preview


def _preview(run: repo.Run) -> Preview:
    s = _summary(run)
    moves = tuple((str(a), str(b), int(n)) for a, b, n in s.get("moves", ()))
    return Preview(run, run.rows_changed, run.skipped_manual, run.aggregate_only, moves, int(s.get("unknown_key_rows", 0)))


def dry_run(conn: Connection, ruleset_id: int, *, scope: Literal["draft", "active"] = "draft",
            max_rows: int = MAX_PREVIEW_ROWS) -> Preview:
    """Store what this version would change across all rows, for an apply to follow."""
    with mapped(), transaction(conn):
        info = repo.get_info(conn, ruleset_id)
        if info is None:
            raise RuleError("not_found", f"no ruleset {ruleset_id}")
        if scope == "active" and info.state != "active":
            raise RuleError("ruleset_changed", "The rules in use have changed. Reload Rules and try again.")
        if scope == "draft" and info.state != "draft":
            raise RuleError("not_a_draft", f"ruleset v{info.version} is {info.state}; only a draft is previewed")
        ruleset = repo.load(conn, ruleset_id)
        active = repo.active_info(conn)
        expires = (_now() + timedelta(seconds=PREVIEW_TTL_SECONDS)).isoformat()
        rid = repo.create_run(conn, "dry_run", ruleset_id, from_ruleset_id=active.id if active else None, expires_at=expires)
        repo.transition(conn, rid, "running")
    engine, rule_ids, chunk = compile_rules(ruleset), repo.rule_ids(conn, ruleset_id), chunk_size(conn)
    moves: Counter[tuple[str, str]] = Counter()
    state = {"cursor": 0, "kept": 0, "aggregate": False}

    def step() -> str:
        rows = transactions_after(conn, state["cursor"], chunk)
        if not rows:
            return "done"
        legs = confirmed_leg_ids(conn)
        found: list[tuple[Transaction, Decision]] = []
        manual = 0
        for t in rows:
            d, skipped = _decide(engine, t, legs)
            manual += skipped
            if d is not None:
                found.append((t, d))
        changes = [_change(t, d, rule_ids) for t, d in found]
        too_many = not state["aggregate"] and state["kept"] + len(changes) > max_rows
        with transaction(conn):
            if too_many:
                repo.make_aggregate_only(conn, rid)
            if state["aggregate"] or too_many:
                repo.record_chunk(conn, rid, [], cursor_txn_id=rows[-1].id, seen=len(rows), skipped_manual=manual,
                                  changed=len(changes))
            else:
                repo.record_chunk(conn, rid, changes, cursor_txn_id=rows[-1].id, seen=len(rows), skipped_manual=manual)
        state["aggregate"] = bool(state["aggregate"] or too_many)
        state["kept"] += 0 if state["aggregate"] else len(changes)
        state["cursor"] = rows[-1].id
        moves.update((t.category_key or "none", d.key or "none") for t, d in found)
        return "done" if len(rows) < chunk else "more"

    if _drive(conn, rid, step) == "stopped":
        return _preview(repo.get_run(conn, rid))  # type: ignore[arg-type]
    summary = {"checksum": info.checksum, "revision": info.revision, "unknown_key_rows": repo.rows_outside_categories(conn, ruleset_id),
               "moves": [[a, b, n] for (a, b), n in moves.most_common(_TOP)]}
    with mapped():
        done = repo.transition(conn, rid, "completed", summary_json=json.dumps(summary))
    return _preview(done)


# apply


def _stale(message: str) -> RuleError:
    return RuleError("preview_stale", message)


def _check_preview(conn: Connection, dry: repo.Run | None) -> repo.Run:
    if dry is None:
        raise _stale("That preview no longer exists; run a new one.")
    if dry.kind != "dry_run" or dry.state != "completed":
        raise RuleError("bad_run_state", f"Run {dry.id} is not a finished preview.")
    if dry.expires_at is not None and datetime.fromisoformat(dry.expires_at) <= _now():
        raise RuleError("preview_expired", "That preview is too old; run a new one.")
    active = repo.active_info(conn)
    if (active.id if active else None) != dry.from_ruleset_id:
        raise _stale("The active ruleset changed since that preview; run a new one.")
    rerun = dry.ruleset_id == dry.from_ruleset_id
    target = active if rerun else repo.get_info(conn, dry.ruleset_id)
    s = _summary(dry)
    if (target is None or target.state != ("active" if rerun else "draft")
            or (target.checksum, target.revision) != (s.get("checksum"), s.get("revision"))):
        raise _stale("The preview no longer matches this ruleset. Run a new one.")
    return dry


def _recount(conn: Connection, dry: repo.Run) -> None:
    """A preview that kept counts only cannot be checked row by row: evaluate once more, read-only, and refuse if the
    number of rows it would change is not the one the preview gave."""
    engine, chunk, cursor, changed = compile_rules(repo.load(conn, dry.ruleset_id)), chunk_size(conn), 0, 0
    while rows := transactions_after(conn, cursor, chunk, up_to_id=dry.cursor_txn_id or 0):
        legs = confirmed_leg_ids(conn)
        changed += sum(_decide(engine, t, legs)[0] is not None for t in rows)
        cursor = rows[-1].id
    if changed != dry.rows_changed:
        raise _stale(f"Rows changed since the preview ({dry.rows_changed} would change then, {changed} now); run a new one.")


def apply(conn: Connection, dry_run_id: int) -> Outcome:
    """Apply a preview to stored rows and activate its ruleset if it is a draft."""
    with mapped():
        dry = _check_preview(conn, repo.get_run(conn, dry_run_id))
        if dry.aggregate_only:
            _recount(conn, dry)
        with transaction(conn):  # a refused start (another run, a ruleset that does not validate) changes nothing
            dry = _check_preview(conn, repo.get_run(conn, dry_run_id))
            rid = repo.create_run(conn, "apply", dry.ruleset_id, from_ruleset_id=dry.from_ruleset_id, dry_run_id=dry.id)
            summary = None
            if dry.ruleset_id == dry.from_ruleset_id:
                summary = json.dumps({"previous_applied_id": svc.applied_id(conn)})
            else:
                repo.activate(conn, dry.ruleset_id)
            repo.transition(conn, rid, "running", summary_json=summary)
    return _go(conn, rid, "apply")


def _go(conn: Connection, run_id: int, kind: str) -> Outcome:
    """Walk a run that is now `running`: here and now, or as a job (the outcome is then the run as it stands, still running;
    a key that a waiting or running job holds is that run's own job, which carries on from the cursor)."""
    if jobs_mode.mode(conn, jobs_mode.RULES_APPLY) == "jobs":
        jobs.enqueue(conn, JOB_TYPE, {"run_id": run_id}, key=job_key(run_id))
        run = repo.get_run(conn, run_id)
        assert run is not None
        return _outcome(run)
    return _run_apply(conn, run_id) if kind == "apply" else _run_undo(conn, run_id)


def _outcome(run: repo.Run) -> Outcome:
    return Outcome(run, run.rows_changed, run.skipped_manual, run.stale, int(_summary(run).get("new_rows", 0)))


def _run_apply(conn: Connection, run_id: int, ctx: Context | None = None) -> Outcome:
    run = repo.get_run(conn, run_id)
    assert run is not None and run.dry_run_id is not None
    dry = repo.get_run(conn, run.dry_run_id)
    assert dry is not None
    engine, rule_ids = compile_rules(repo.load(conn, run.ruleset_id)), repo.rule_ids(conn, run.ruleset_id)
    bound, chunk = dry.cursor_txn_id or 0, chunk_size(conn)  # rows added after the preview are not part of this apply

    def step() -> str:
        with _tx(conn, ctx):
            cursor = (repo.get_run(conn, run_id) or run).cursor_txn_id or 0
            rows = transactions_after(conn, cursor, chunk, up_to_id=bound)
            if not rows:
                return "done"
            legs = confirmed_leg_ids(conn)
            previews = {} if dry.aggregate_only else {
                c.txn_id: c for c in repo.changes(conn, dry.id, after_txn_id=cursor, limit=len(rows))}
            moves: list[RuleMove] = []
            log_: list[repo.Change] = []
            manual = stale = 0
            for t in rows:
                d, skipped = _decide(engine, t, legs)
                manual += skipped
                if t.category_source == "manual":
                    continue
                p = previews.get(t.id)
                if not dry.aggregate_only:
                    if p is None and d is None:
                        continue
                    if p is None or d is None or not _as_previewed(t, d, p):
                        stale += 1
                        continue
                if d is not None:
                    moves.append(RuleMove(t.id, t.category_key, t.category_source, d.key, d.source))
                    log_.append(_change(t, d, rule_ids))
            written = move_rule_categories(conn, moves)
            kept = [c for c in log_ if c.txn_id in written]
            repo.record_chunk(conn, run_id, kept, cursor_txn_id=rows[-1].id, seen=len(rows), skipped_manual=manual,
                              stale=stale + len(log_) - len(kept))
            return "done" if len(rows) < chunk or rows[-1].id >= bound else "more"

    if _drive(conn, run_id, step, ctx) == "stopped":
        return _outcome(repo.get_run(conn, run_id))  # type: ignore[arg-type]
    with _tx(conn, ctx):
        done = repo.transition(conn, run_id, "completed",
                               summary_json=json.dumps({**_summary(run), "new_rows": count_after(conn, bound),
                                                        "preview_changed": dry.rows_changed}))
        svc.set_applied(conn, done.ruleset_id)
        prune_logs(conn)
    return _outcome(done)


def _as_previewed(t: Transaction, d: Decision, p: repo.Change) -> bool:
    return ((t.category_key, t.category_source) == (p.before_key, p.before_source)
            and (d.key, d.source) == (p.after_key, p.after_source))


# stop, resume


def cancel(conn: Connection, run_id: int) -> repo.Run:
    """Stop a pending or running run. A chunk already written stays, and the run can be resumed or undone."""
    svc.run(conn, run_id)
    with mapped():
        return repo.transition(conn, run_id, "cancelled")


def resume(conn: Connection, run_id: int) -> Outcome:
    """Carry on a failed or cancelled apply or undo from its cursor. An apply is resumed only while its ruleset is the
    active one: rows must not be moved onto rules that something else has replaced."""
    with mapped():
        run = svc.run(conn, run_id)
        if run.kind == "dry_run" or run.state not in ("failed", "cancelled"):
            raise RuleError("bad_run_state", f"Run {run_id} is not a stopped apply or undo.")
        if run.kind == "apply":
            active = repo.active_info(conn)
            if active is None or active.id != run.ruleset_id:
                raise RuleError("ruleset_changed", "Another ruleset is active now, so this apply is not carried on. Undo it instead.")
        repo.transition(conn, run_id, "running")
    return _go(conn, run_id, run.kind)


# undo


def undo(conn: Connection, run_id: int, *, reactivate: bool = True) -> Outcome:
    """Reverse an apply, row by row, where the row still holds what the apply gave it; the others are conflicts, listed by
    `conflicts`. With `reactivate`, the ruleset that was active before is put back at the end, unless something else
    has been active since."""
    with mapped(), transaction(conn):
        applied = svc.run(conn, run_id)
        if applied.kind != "apply":
            raise RuleError("bad_run_state", f"Run {run_id} is not an apply.")
        if applied.state in ("undone", "partially_undone"):
            raise RuleError("already_undone", f"Run {run_id} was already undone.")
        if applied.state in ("pending", "running"):
            raise RuleError("bad_run_state", f"Run {run_id} is still {applied.state}.")
        for earlier in repo.undo_runs_of(conn, run_id):
            if earlier.state in ("failed", "cancelled"):
                raise RuleError("undo_unfinished", f"Undo run {earlier.id} stopped part way; resume it.")
        if applied.rows_changed and not repo.count_changes(conn, run_id):
            raise RuleError("log_pruned", "The record of what that run changed has been cleared, so it cannot be undone.")
        uid = repo.create_run(conn, "undo", applied.ruleset_id, from_ruleset_id=applied.from_ruleset_id, undoes_run_id=run_id)
        repo.transition(conn, uid, "running", summary_json=json.dumps({"reactivate": reactivate}))
    return _go(conn, uid, "undo")


def _run_undo(conn: Connection, undo_id: int, ctx: Context | None = None) -> Outcome:
    run = repo.get_run(conn, undo_id)
    assert run is not None and run.undoes_run_id is not None
    applied_id, chunk = run.undoes_run_id, chunk_size(conn)

    def step() -> str:
        with _tx(conn, ctx):
            cursor = (repo.get_run(conn, undo_id) or run).cursor_txn_id or 0
            entries = repo.changes(conn, applied_id, after_txn_id=cursor, limit=chunk)
            if not entries:
                return "done"
            written = move_rule_categories(conn, [
                RuleMove(e.txn_id, e.after_key, e.after_source, e.before_key, e.before_source) for e in entries])
            back = [repo.Change(e.txn_id, e.after_key, e.after_source, e.before_key, e.before_source, None, "none")
                    for e in entries if e.txn_id in written]
            repo.record_chunk(conn, undo_id, back, cursor_txn_id=entries[-1].txn_id, seen=len(entries),
                              stale=len(entries) - len(back))
            return "done" if len(entries) < chunk else "more"

    if _drive(conn, undo_id, step, ctx) == "stopped":
        return _outcome(repo.get_run(conn, undo_id))  # type: ignore[arg-type]
    with _tx(conn, ctx):
        now = repo.get_run(conn, undo_id) or run
        applied = repo.get_run(conn, applied_id)
        assert applied is not None
        summary, active, before = _summary(now), repo.active_info(conn), applied.from_ruleset_id
        put_back = False
        if summary.get("reactivate") and before is not None and active is not None and active.id == applied.ruleset_id:
            previous = repo.get_info(conn, before)
            if previous is not None and previous.state == "retired":
                repo.reactivate(conn, before)
                put_back = True
        done = repo.transition(conn, undo_id, "completed", summary_json=json.dumps({**summary, "reactivated": put_back}))
        repo.transition(conn, applied_id, "undone" if now.stale == 0 else "partially_undone")
        svc.set_applied(conn, _summary(applied).get("previous_applied_id", before))
        prune_logs(conn)
    return _outcome(done)


def conflicts(conn: Connection, undo_run_id: int, limit: int = 1000) -> list[int]:
    """Row ids an undo left alone because they changed since the apply, by id."""
    run = svc.run(conn, undo_run_id)
    if run.undoes_run_id is None:
        raise RuleError("bad_run_state", f"Run {undo_run_id} is not an undo.")
    return repo.unmatched_changes(conn, run.undoes_run_id, undo_run_id, limit)


# keeping and recovering


def prune_logs(conn: Connection, keep: int = KEEP_RUNS) -> int:
    """Clear the change log of every apply and undo but the newest `keep`, and of previews past their time that no
    unfinished apply still follows. The runs stay; an apply whose log is gone cannot be undone. Returns entries removed."""
    runs = repo.list_runs(conn, limit=100_000)  # newest first
    needed = {r.dry_run_id for r in runs if r.kind == "apply" and r.state in _UNFINISHED and r.dry_run_id is not None}
    now, seen, removed = _now(), 0, 0
    with transaction(conn):
        for r in runs:
            if r.kind == "dry_run":
                if r.expires_at is not None and datetime.fromisoformat(r.expires_at) <= now and r.id not in needed:
                    removed += repo.delete_changes(conn, r.id)
                continue
            seen += 1
            if seen > keep and r.state not in ("pending", "running"):
                removed += repo.delete_changes(conn, r.id)
    return removed


def recover(conn: Connection) -> list[int]:
    """At startup: a run still pending or running was cut short by a stop of the app, and nothing is working on it. Mark
    it failed, with its cursor and log as they were committed, so the slot is free and it can be resumed. A run that a
    job holds (waiting or running) is left alone: the job carries it on. Returns the ids."""
    ids: list[int] = []
    for run in repo.unfinished_runs(conn):
        if jobs_repo.active_by_key(conn, job_key(run.id)) is not None:
            continue
        repo.transition(conn, run.id, "failed", error="interrupted: the app stopped while it was running")
        log.warning("rules run %s (%s) was left %s by a stop; it is marked failed and can be resumed", run.id, run.kind, run.state)
        ids.append(run.id)
    return ids


@jobs.register(JOB_TYPE)
def run_job(ctx: Context) -> None:
    """Walk a run from its cursor. Nothing to do when the run is no longer running (cancelled, failed or finished since
    the job was added). A failure of the run itself marks the run failed, as in a request, and ends the job for good: the
    person resumes the run, which makes a new job. A cancel of the job stops the run between chunks, as a cancel of the
    run does, and leaves it cancelled so that it can be resumed."""
    run_id = int(str(ctx.payload["run_id"]))
    run = repo.get_run(ctx.conn, run_id)
    if run is None or run.state != "running":
        return
    try:
        if run.kind == "apply":
            _run_apply(ctx.conn, run_id, ctx)
        elif run.kind == "undo":
            _run_undo(ctx.conn, run_id, ctx)
    except RuleError as e:
        raise PermanentError(e.code) from None
    except Cancelled:
        try:
            repo.transition(ctx.conn, run_id, "cancelled")
        except repo.BadRunState:
            pass
        raise
