import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field

from app.api.deps import Conn
from app.repo.rules import Change, Run, RulesetInfo
from app.services import rules as service
from app.services import rules_apply
from app.services.rules import RuleError

router = APIRouter(prefix="/api/rules", tags=["rules"])

_STATUS = {
    "not_found": 404, "not_a_draft": 409, "stale_ruleset": 409, "invalid_ruleset": 422, "in_use": 409,
    "no_active_ruleset": 409, "run_busy": 409, "bad_run_state": 409, "run_failed": 500, "preview_stale": 409,
    "preview_expired": 410, "ruleset_changed": 409, "already_undone": 409, "undo_unfinished": 409, "log_pruned": 410,
    "apply_not_enabled": 409, "draft_exists": 409,
}
MAX_RUNS = 200
MAX_CHANGES = 1000


class RulesetInfoOut(BaseModel):
    id: int
    version: int
    parent_version: int | None
    state: str  # draft | active | retired
    source: str  # seed | user | ai
    revision: int  # counts a draft's edits; an edit names the one it read
    checksum: str
    note: str | None
    created_at: str
    activated_at: str | None
    retired_at: str | None


class RunOut(BaseModel):
    id: int
    kind: str  # dry_run | apply | undo
    state: str  # pending | running | completed | failed | cancelled | undone | partially_undone
    ruleset_id: int
    from_ruleset_id: int | None
    dry_run_id: int | None
    undoes_run_id: int | None
    cursor_txn_id: int | None
    aggregate_only: bool
    rows_seen: int
    rows_changed: int
    skipped_manual: int
    stale: int
    error: str | None  # the kind of failure, never its text
    created_at: str
    started_at: str | None
    finished_at: str | None
    expires_at: str | None
    summary: dict[str, Any] | None


class StatusOut(BaseModel):
    active: RulesetInfoOut | None
    applied_id: int | None  # the ruleset the rows were last brought to
    in_sync: bool
    run: RunOut | None  # the apply or undo in flight
    apply_enabled: bool
    rulesets: list[RulesetInfoOut]  # newest version first


class RulesetOut(BaseModel):
    info: RulesetInfoOut
    ruleset: dict[str, Any]  # categories, rules and refund_category, as `PUT` takes them


class DraftIn(BaseModel):
    from_id: Annotated[int | None, Field(ge=1)] = None  # a ruleset to copy; the active one when absent
    note: Annotated[str | None, Field(max_length=500)] = None


class EditIn(BaseModel):
    ruleset: dict[str, Any]
    expected_revision: Annotated[int, Field(ge=1)]
    note: Annotated[str | None, Field(max_length=500)] = None


class ActivatedOut(BaseModel):
    info: RulesetInfoOut
    unknown_key_rows: int  # stored rows whose category the rules lack; they keep it and are in no total


class MoveOut(BaseModel):
    from_key: str  # "none" when the row has no category
    to_key: str
    rows: int


class PreviewOut(BaseModel):
    run: RunOut
    changed: int
    skipped_manual: int
    aggregate_only: bool
    moves: list[MoveOut]  # the most common, first
    unknown_key_rows: int


class ApplyIn(BaseModel):
    dry_run_id: Annotated[int, Field(ge=1)]


class UndoIn(BaseModel):
    reactivate: bool = True  # put the previous ruleset back when the undo finishes


class OutcomeOut(BaseModel):
    run: RunOut
    applied: int  # rows changed (an undo: rows put back)
    skipped_manual: int
    stale: int  # an apply: rows changed since the preview; an undo: conflicts
    new_rows: int


class RunsOut(BaseModel):
    items: list[RunOut]


class ChangeOut(BaseModel):
    txn_id: int
    before_key: str | None
    before_source: str
    after_key: str | None
    after_source: str
    rule_id: int | None
    rule: str | None  # the name of the rule that decided it (for a refund, the expense rule it matched)
    via: str  # rule | refund | confirmed_transfer | none


class ChangesOut(BaseModel):
    items: list[ChangeOut]
    next_after: int | None  # pass as `after` for the next page; null when this was the last


class ConflictsOut(BaseModel):
    items: list[int]  # row ids an undo left alone because they changed since the apply


@contextmanager
def _refusals() -> Iterator[None]:
    try:
        yield
    except RuleError as e:
        raise HTTPException(status_code=_STATUS[e.code], detail={"code": e.code, "message": str(e)}) from None


def _info(i: RulesetInfo) -> RulesetInfoOut:
    return RulesetInfoOut(id=i.id, version=i.version, parent_version=i.parent_version, state=i.state, source=i.source,
                          revision=i.revision, checksum=i.checksum, note=i.note, created_at=i.created_at,
                          activated_at=i.activated_at, retired_at=i.retired_at)


def _run(r: Run) -> RunOut:
    return RunOut(id=r.id, kind=r.kind, state=r.state, ruleset_id=r.ruleset_id, from_ruleset_id=r.from_ruleset_id,
                  dry_run_id=r.dry_run_id, undoes_run_id=r.undoes_run_id, cursor_txn_id=r.cursor_txn_id,
                  aggregate_only=r.aggregate_only, rows_seen=r.rows_seen, rows_changed=r.rows_changed,
                  skipped_manual=r.skipped_manual, stale=r.stale, error=r.error, created_at=r.created_at,
                  started_at=r.started_at, finished_at=r.finished_at, expires_at=r.expires_at,
                  summary=json.loads(r.summary_json) if r.summary_json else None)


def _outcome(o: rules_apply.Outcome) -> OutcomeOut:
    return OutcomeOut(run=_run(o.run), applied=o.applied, skipped_manual=o.skipped_manual, stale=o.stale, new_rows=o.new_rows)


def _change(c: Change) -> ChangeOut:
    return ChangeOut(txn_id=c.txn_id, before_key=c.before_key, before_source=c.before_source, after_key=c.after_key,
                     after_source=c.after_source, rule_id=c.rule_id, rule=c.rule_ref, via=c.via)


@router.get("", response_model=StatusOut)
def get_status(conn: Conn) -> StatusOut:
    """The active ruleset, whether the rows are on it, the run in flight and every ruleset kept."""
    s = service.status(conn)
    return StatusOut(active=_info(s.active) if s.active else None, applied_id=s.applied_id, in_sync=s.in_sync,
                     run=_run(s.run) if s.run else None, apply_enabled=s.apply_enabled,
                     rulesets=[_info(i) for i in service.list_rulesets(conn)])


@router.get("/runs", response_model=RunsOut)
def list_runs(conn: Conn, limit: Annotated[int, Query(ge=1, le=MAX_RUNS)] = 50) -> RunsOut:
    """Previews, applies and undos, newest first."""
    return RunsOut(items=[_run(r) for r in service.runs(conn, limit)])


@router.get("/runs/{run_id}", response_model=RunOut)
def get_run(run_id: int, conn: Conn) -> RunOut:
    with _refusals():
        return _run(service.run(conn, run_id))


@router.get("/runs/{run_id}/changes", response_model=ChangesOut)
def get_changes(run_id: int, conn: Conn, after: Annotated[int, Query(ge=0)] = 0,
                limit: Annotated[int, Query(ge=1, le=MAX_CHANGES)] = MAX_CHANGES) -> ChangesOut:
    """What a preview would change, or what an apply or undo changed, by row id: keys, sources and the deciding rule."""
    with _refusals():
        items = service.changes(conn, run_id, after, limit)
    return ChangesOut(items=[_change(c) for c in items], next_after=items[-1].txn_id if len(items) == limit else None)


@router.get("/runs/{run_id}/conflicts", response_model=ConflictsOut)
def get_conflicts(run_id: int, conn: Conn) -> ConflictsOut:
    with _refusals():
        return ConflictsOut(items=rules_apply.conflicts(conn, run_id))


@router.post("/runs/{run_id}/undo", response_model=OutcomeOut)
def undo_run(run_id: int, conn: Conn, body: UndoIn | None = None) -> OutcomeOut:
    """Reverse an apply where its rows still hold what it gave them. Runs in this request."""
    with _refusals():
        service.require_apply_enabled(conn)
        return _outcome(rules_apply.undo(conn, run_id, reactivate=body.reactivate if body else True))


@router.post("/runs/{run_id}/resume", response_model=OutcomeOut)
def resume_run(run_id: int, conn: Conn) -> OutcomeOut:
    """Carry on a failed or cancelled apply or undo from where it stopped. Runs in this request."""
    with _refusals():
        service.require_apply_enabled(conn)
        return _outcome(rules_apply.resume(conn, run_id))


@router.post("/runs/{run_id}/cancel", response_model=RunOut)
def cancel_run(run_id: int, conn: Conn) -> RunOut:
    with _refusals():
        return _run(rules_apply.cancel(conn, run_id))


@router.post("/drafts", response_model=RulesetInfoOut, status_code=201)
def new_draft(body: DraftIn, conn: Conn) -> RulesetInfoOut:
    """A copy of the active ruleset (or of `from_id`) to edit. Nothing else changes."""
    with _refusals():
        return _info(service.new_draft(conn, body.from_id, note=body.note))


@router.post("/apply", response_model=OutcomeOut)
def apply_preview(body: ApplyIn, conn: Conn) -> OutcomeOut:
    """Activate the draft a preview was made from and move the rows onto it, in this request."""
    with _refusals():
        service.require_apply_enabled(conn)
        return _outcome(rules_apply.apply(conn, body.dry_run_id))


@router.get("/{ruleset_id}", response_model=RulesetOut)
def get_ruleset(ruleset_id: int, conn: Conn) -> RulesetOut:
    with _refusals():
        info, content = service.get(conn, ruleset_id)
    return RulesetOut(info=_info(info), ruleset=content.model_dump(mode="json"))


@router.put("/{ruleset_id}", response_model=RulesetInfoOut)
def edit_draft(ruleset_id: int, body: EditIn, conn: Conn) -> RulesetInfoOut:
    """Replace a draft's categories and rules. `expected_revision` is the one that was read: an older one is 409."""
    with _refusals():
        content = service.parse(body.ruleset)
        return _info(service.edit_draft(conn, ruleset_id, content, expected_revision=body.expected_revision, note=body.note))


@router.delete("/{ruleset_id}", status_code=204)
def discard_draft(ruleset_id: int, conn: Conn) -> Response:
    with _refusals():
        service.discard_draft(conn, ruleset_id)
    return Response(status_code=204)


@router.post("/{ruleset_id}/activate", response_model=ActivatedOut)
def activate(ruleset_id: int, conn: Conn) -> ActivatedOut:
    """Make a draft the ruleset new rows are categorised by. Stored rows stay as they are until an apply."""
    with _refusals():
        done = service.activate(conn, ruleset_id)
    return ActivatedOut(info=_info(done.info), unknown_key_rows=done.unknown_key_rows)


@router.post("/{ruleset_id}/dry-run", response_model=PreviewOut)
def dry_run(ruleset_id: int, conn: Conn) -> PreviewOut:
    """What a draft would change over every row; nothing is written to the rows. Runs in this request."""
    with _refusals():
        p = rules_apply.dry_run(conn, ruleset_id)
    return PreviewOut(run=_run(p.run), changed=p.changed, skipped_manual=p.skipped_manual, aggregate_only=p.aggregate_only,
                      moves=[MoveOut(from_key=a, to_key=b, rows=n) for a, b, n in p.moves], unknown_key_rows=p.unknown_key_rows)
