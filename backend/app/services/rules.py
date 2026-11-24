"""Rulesets as the owner works with them: copy into a draft, edit it, activate it, and say what the rows are on.

Moving rows onto a ruleset (preview, apply, resume, undo) is `rules_apply`. Nothing here reads a row."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from pydantic import ValidationError

from app.repo import rules as repo
from app.repo import settings
from app.repo.db import Connection, transaction
from app.rules.ruleset import RuleSet
from app.services import rules_mode

APPLIED_KEY = "ruleset_applied_id"  # app_setting holds whole numbers; 0 means none


CODES = ("not_found", "not_a_draft", "stale_ruleset", "invalid_ruleset", "in_use", "no_active_ruleset", "run_busy",
         "bad_run_state", "run_failed", "preview_stale", "preview_expired", "ruleset_changed", "already_undone",
         "undo_unfinished", "log_pruned", "apply_not_enabled", "draft_exists")


class RuleError(Exception):
    """Something the owner can act on; `code` is one of CODES."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


_CODES: tuple[tuple[type[Exception], str], ...] = (
    (repo.RulesetNotFound, "not_found"), (repo.NotADraft, "not_a_draft"), (repo.NotRetired, "not_a_draft"),
    (repo.StaleRuleset, "stale_ruleset"), (repo.InvalidRuleset, "invalid_ruleset"), (repo.InUse, "in_use"),
    (repo.RunBusy, "run_busy"), (repo.BadRunState, "bad_run_state"))


@contextmanager
def mapped() -> Iterator[None]:
    """The repo's plain exceptions as a RuleError with a code."""
    try:
        yield
    except tuple(e for e, _ in _CODES) as e:
        raise RuleError(next(c for t, c in _CODES if isinstance(e, t)), str(e)) from e


def parse(raw: object) -> RuleSet:
    """A ruleset from JSON-like data, or invalid_ruleset naming the first problem and where it is."""
    try:
        return RuleSet.model_validate(raw)
    except ValidationError as e:
        first = e.errors()[0]
        where = ".".join(str(p) for p in first["loc"])
        raise RuleError("invalid_ruleset", f"{where + ': ' if where else ''}{first['msg']}") from None


@dataclass(frozen=True)
class Status:
    active: repo.RulesetInfo | None
    applied_id: int | None  # the ruleset the rows were last brought to, by a finished apply or undo
    in_sync: bool  # the rows are on the active ruleset; when not, the Rules page says it is applying, or not applied
    run: repo.Run | None  # the apply or undo in flight
    apply_enabled: bool  # the engine is db: the rules in use are the stored ones, so rows may be moved onto them


def applied_id(conn: Connection) -> int | None:
    saved = settings.get_all(conn).get(APPLIED_KEY, 0)
    return saved or None


def set_applied(conn: Connection, ruleset_id: int | None) -> None:
    settings.set_many(conn, {APPLIED_KEY: ruleset_id or 0})


def status(conn: Connection) -> Status:
    active = repo.active_info(conn)
    applied = applied_id(conn)
    return Status(active, applied, active is not None and applied == active.id, repo.active_run(conn), apply_enabled(conn))


def apply_enabled(conn: Connection) -> bool:
    """Moving stored rows onto a ruleset needs the engine to be `db`: in the other modes reports read categories.yaml, and
    an apply could give rows keys they would count as unknown."""
    return rules_mode.mode(conn) == "db"


def require_apply_enabled(conn: Connection) -> None:
    if not apply_enabled(conn):
        raise RuleError("apply_not_enabled", "The stored rules are not in use yet: set the rules engine to db "
                                             "(python -m app.tools.rules_mode db) first.")


def list_rulesets(conn: Connection) -> list[repo.RulesetInfo]:
    """Newest version first."""
    return repo.list_infos(conn)


def get(conn: Connection, ruleset_id: int) -> tuple[repo.RulesetInfo, RuleSet]:
    with mapped():
        info = repo.get_info(conn, ruleset_id)
        if info is None:
            raise RuleError("not_found", f"no ruleset {ruleset_id}")
        return info, repo.load(conn, ruleset_id)


def run(conn: Connection, run_id: int) -> repo.Run:
    found = repo.get_run(conn, run_id)
    if found is None:
        raise RuleError("not_found", f"no run {run_id}")
    return found


def runs(conn: Connection, limit: int = 50) -> list[repo.Run]:
    """Newest first."""
    return repo.list_runs(conn, limit)


def changes(conn: Connection, run_id: int, after_txn_id: int = 0, limit: int = 1000) -> list[repo.Change]:
    """A run's log by row id: the proposals of a preview, the rows an apply or undo changed."""
    run(conn, run_id)
    return repo.changes(conn, run_id, after_txn_id=after_txn_id, limit=limit)


def new_draft(conn: Connection, from_id: int | None = None, *, note: str | None = None) -> repo.RulesetInfo:
    """A copy of a ruleset (the active one unless `from_id` names another, a retired one to go back to it) as a draft that
    names it as its parent. Nothing else changes. One draft is open at a time: a second would be copied from rules that
    may since have been replaced, and activating it would drop what the first brought in."""
    with mapped(), transaction(conn):
        if (open_draft := next((i for i in repo.list_infos(conn) if i.state == "draft"), None)) is not None:
            raise RuleError("draft_exists", f"Version {open_draft.version} is already a draft; edit it or discard it first.")
        source = repo.get_info(conn, from_id) if from_id is not None else repo.active_info(conn)
        if source is None:
            if from_id is not None:
                raise RuleError("not_found", f"no ruleset {from_id}")
            raise RuleError("no_active_ruleset", "There is no active ruleset to copy; import categories.yaml first.")
        return repo.create_draft(conn, repo.load(conn, source.id), source="user", note=note, parent_version=source.version)


def _drop_previews(conn: Connection, ruleset_id: int) -> None:
    """The previews of a draft show what its old content would do; they are not kept once it changes. A preview an apply
    has followed stays (InUse): that draft is no longer a draft."""
    for run in repo.list_runs(conn, limit=10_000):
        if run.kind == "dry_run" and run.ruleset_id == ruleset_id:
            repo.delete_run(conn, run.id)


def edit_draft(conn: Connection, ruleset_id: int, ruleset: RuleSet, *, expected_revision: int,
               note: str | None = None) -> repo.RulesetInfo:
    """Replace a draft's categories and rules. `expected_revision` is the one the caller read; an edit from an older one
    is stale_ruleset. The draft's previews go with the old content."""
    with mapped(), transaction(conn):
        info = repo.get_info(conn, ruleset_id)
        if info is not None and info.state == "draft" and info.revision == expected_revision:
            _drop_previews(conn, ruleset_id)
        return repo.replace_draft(conn, ruleset_id, ruleset, expected_revision=expected_revision, note=note)


def discard_draft(conn: Connection, ruleset_id: int) -> None:
    with mapped(), transaction(conn):
        info = repo.get_info(conn, ruleset_id)
        if info is not None and info.state == "draft":
            _drop_previews(conn, ruleset_id)
        repo.discard_draft(conn, ruleset_id)


@dataclass(frozen=True)
class Activated:
    info: repo.RulesetInfo
    unknown_key_rows: int  # stored rows whose category these rules do not have: they keep it and are in no total


def activate(conn: Connection, ruleset_id: int) -> Activated:
    """Make a draft the ruleset that new rows are categorised by. Stored rows stay as they are until an apply moves them,
    so the status says the rows are not on it yet. Refused while an apply or undo is in flight."""
    with mapped(), transaction(conn):
        if (run := repo.active_run(conn)) is not None:
            raise RuleError("run_busy", f"Run {run.id} is {run.state}; the active ruleset does not change under it.")
        info = repo.activate(conn, ruleset_id)
        return Activated(info, repo.rows_outside_categories(conn, info.id))
