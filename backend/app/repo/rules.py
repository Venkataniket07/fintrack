"""Rulesets and rule runs: SQL only. A ruleset is stored as a snapshot (`RuleSet` from app/rules) that is edited only
while it is a draft; a run is one pass of the rules over stored rows, with a change log that commits together with its
cursor. Errors are plain exceptions here; the service maps them to codes."""

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import ValidationError

from app.repo.db import transaction, utc_now
from app.rules.ruleset import RuleSet

SOURCES = ("seed", "user", "ai")
RUN_KINDS = ("dry_run", "apply", "undo")
# From each state, the states a run may move to. A failed or cancelled run is resumed by moving it back to running, or,
# when it is an apply that changed some rows, undone.
_NEXT: dict[str, frozenset[str]] = {
    "pending": frozenset({"running", "cancelled", "failed"}),
    "running": frozenset({"completed", "failed", "cancelled"}),
    "failed": frozenset({"running", "undone", "partially_undone"}),
    "cancelled": frozenset({"running", "undone", "partially_undone"}),
    "completed": frozenset({"undone", "partially_undone"}),
    "partially_undone": frozenset({"undone"}),
    "undone": frozenset(),
}


class RulesetNotFound(LookupError):
    pass


class NotADraft(Exception):
    """Only a draft is edited, discarded or activated."""


class StaleRuleset(Exception):
    """The draft was edited since the revision the caller read."""


class InvalidRuleset(Exception):
    """A stored snapshot that does not validate, or whose content no longer matches its checksum."""


class NotRetired(Exception):
    """Only a retired ruleset is put back as the active one."""


class InUse(Exception):
    """The ruleset is active or a run points at it."""


class RunBusy(Exception):
    """Another apply or undo is pending or running."""


class BadRunState(Exception):
    """The run is missing, or not in a state the step needs."""


@dataclass(frozen=True)
class RulesetInfo:
    id: int
    version: int
    parent_version: int | None
    state: str  # draft | active | retired
    source: str  # seed | user | ai
    source_sha256: str | None  # of the categories.yaml a seed was read from
    revision: int  # counts a draft's edits
    checksum: str
    note: str | None
    created_at: str
    activated_at: str | None
    retired_at: str | None


_INFO = ("id, version, parent_version, state, source, source_sha256, revision, checksum, note, created_at,"
         " activated_at, retired_at")


def _info(row: tuple[object, ...]) -> RulesetInfo:
    return RulesetInfo(*row)  # type: ignore[arg-type]


def get_info(conn: sqlite3.Connection, ruleset_id: int) -> RulesetInfo | None:
    row = conn.execute(f"SELECT {_INFO} FROM ruleset WHERE id = ?", (ruleset_id,)).fetchone()
    return _info(row) if row else None


def active_info(conn: sqlite3.Connection) -> RulesetInfo | None:
    row = conn.execute(f"SELECT {_INFO} FROM ruleset WHERE state = 'active'").fetchone()
    return _info(row) if row else None


def list_infos(conn: sqlite3.Connection) -> list[RulesetInfo]:
    """Newest version first."""
    return [_info(r) for r in conn.execute(f"SELECT {_INFO} FROM ruleset ORDER BY version DESC")]


def find_by_checksum(conn: sqlite3.Connection, checksum: str) -> RulesetInfo | None:
    """The newest ruleset, in any state, with this content."""
    row = conn.execute(f"SELECT {_INFO} FROM ruleset WHERE checksum = ? ORDER BY version DESC LIMIT 1", (checksum,)).fetchone()
    return _info(row) if row else None


def rows_outside_categories(conn: sqlite3.Connection, ruleset_id: int) -> int:
    """Stored rows whose category is not one of this ruleset's: they keep it, and sit in no total."""
    return conn.execute(
        'SELECT count(*) FROM "transaction" WHERE category_key IS NOT NULL AND category_key NOT IN'
        " (SELECT key FROM ruleset_category WHERE ruleset_id = ?)", (ruleset_id,)).fetchone()[0]


def _need(conn: sqlite3.Connection, ruleset_id: int) -> RulesetInfo:
    info = get_info(conn, ruleset_id)
    if info is None:
        raise RulesetNotFound(f"no ruleset {ruleset_id}")
    return info


def _canonical(condition: object) -> str:
    return json.dumps(condition, sort_keys=True, separators=(",", ":"))


def _write_body(conn: sqlite3.Connection, ruleset_id: int, rs: RuleSet) -> None:
    conn.executemany(
        "INSERT INTO ruleset_category (ruleset_id, key, label, kind, exclude_from_spend, position) VALUES (?, ?, ?, ?, ?, ?)",
        [(ruleset_id, c.key, c.label, c.kind, int(c.exclude_from_spend), i) for i, c in enumerate(rs.categories)])
    conn.executemany(
        "INSERT INTO ruleset_rule (ruleset_id, ref, priority, category_key, when_json, refund_eligible)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        [(ruleset_id, r.ref, r.priority, r.category, _canonical(r.when.model_dump(mode="json")), int(r.refund_eligible))
         for r in rs.rules])


def create_draft(conn: sqlite3.Connection, rs: RuleSet, *, source: str, note: str | None = None,
                 parent_version: int | None = None, source_sha256: str | None = None) -> RulesetInfo:
    """Store `rs` as a new draft, numbered one above the highest version kept."""
    if source not in SOURCES:
        raise ValueError(f"source must be one of {', '.join(SOURCES)}")
    with transaction(conn):
        version = conn.execute("SELECT COALESCE(MAX(version), 0) + 1 FROM ruleset").fetchone()[0]
        rid = conn.execute(
            "INSERT INTO ruleset (version, parent_version, state, source, source_sha256, refund_category, checksum, note,"
            " created_at) VALUES (?, ?, 'draft', ?, ?, ?, ?, ?, ?)",
            (version, parent_version, source, source_sha256, rs.refund_category, rs.checksum(), note, utc_now())).lastrowid
        assert rid is not None
        _write_body(conn, rid, rs)
    return _need(conn, rid)


def replace_draft(conn: sqlite3.Connection, ruleset_id: int, rs: RuleSet, *, expected_revision: int,
                  note: str | None = None) -> RulesetInfo:
    """Replace a draft's categories and rules whole. `expected_revision` is the one the caller read: two edits from the
    same revision cannot both be kept."""
    with transaction(conn):
        info = _need(conn, ruleset_id)
        if info.state != "draft":
            raise NotADraft(f"ruleset v{info.version} is {info.state}; copy it into a new draft to change it")
        if info.revision != expected_revision:
            raise StaleRuleset(f"ruleset v{info.version} was edited (revision {info.revision}, not {expected_revision})")
        conn.execute("UPDATE ruleset SET revision = revision + 1, refund_category = ?, checksum = ?, note = ? WHERE id = ?",
                     (rs.refund_category, rs.checksum(), info.note if note is None else note, ruleset_id))
        conn.execute("DELETE FROM ruleset_rule WHERE ruleset_id = ?", (ruleset_id,))
        conn.execute("DELETE FROM ruleset_category WHERE ruleset_id = ?", (ruleset_id,))
        _write_body(conn, ruleset_id, rs)
    return _need(conn, ruleset_id)


def discard_draft(conn: sqlite3.Connection, ruleset_id: int) -> None:
    with transaction(conn):
        info = _need(conn, ruleset_id)
        if info.state != "draft":
            raise NotADraft(f"ruleset v{info.version} is {info.state}, not a draft")
        _delete(conn, info)


def delete_ruleset(conn: sqlite3.Connection, ruleset_id: int) -> None:
    """Remove a draft or a retired ruleset that no run points at. The active one stays."""
    with transaction(conn):
        _delete(conn, _need(conn, ruleset_id))


def _delete(conn: sqlite3.Connection, info: RulesetInfo) -> None:
    if info.state == "active":
        raise InUse(f"ruleset v{info.version} is the active one")
    try:
        conn.execute("DELETE FROM ruleset WHERE id = ?", (info.id,))
    except sqlite3.IntegrityError as e:
        raise InUse(f"a run uses ruleset v{info.version}") from e


def load(conn: sqlite3.Connection, ruleset_id: int) -> RuleSet:
    """The snapshot as a validated `RuleSet`."""
    info = _need(conn, ruleset_id)
    refund = conn.execute("SELECT refund_category FROM ruleset WHERE id = ?", (ruleset_id,)).fetchone()[0]
    categories = [{"key": k, "label": label, "kind": kind, "exclude_from_spend": bool(ex)}
                  for k, label, kind, ex in conn.execute(
                      "SELECT key, label, kind, exclude_from_spend FROM ruleset_category WHERE ruleset_id = ?"
                      " ORDER BY position", (ruleset_id,))]
    rule_rows = [{"ref": ref, "priority": priority, "category": key, "when": json.loads(when), "refund_eligible": bool(el)}
                 for ref, priority, key, when, el in conn.execute(
                     "SELECT ref, priority, category_key, when_json, refund_eligible FROM ruleset_rule"
                     " WHERE ruleset_id = ? ORDER BY priority", (ruleset_id,))]
    try:
        return RuleSet.model_validate({"categories": categories, "rules": rule_rows, "refund_category": refund})
    except ValidationError as e:
        raise InvalidRuleset(f"ruleset v{info.version} does not validate: {e.errors()[0]['msg']}") from e


def load_active(conn: sqlite3.Connection) -> tuple[RulesetInfo, RuleSet] | None:
    info = active_info(conn)
    return None if info is None else (info, load(conn, info.id))


def activate(conn: sqlite3.Connection, ruleset_id: int) -> RulesetInfo:
    """Make a draft the active ruleset and retire the one that was, in one transaction. The whole snapshot is read back
    and checked first: it must validate and match the checksum written with it. Otherwise nothing changes."""
    with transaction(conn):
        info = _need(conn, ruleset_id)
        if info.state != "draft":
            raise NotADraft(f"ruleset v{info.version} is {info.state}; only a draft can be activated")
        if load(conn, ruleset_id).checksum() != info.checksum:
            raise InvalidRuleset(f"ruleset v{info.version} no longer matches its checksum")
        now = utc_now()
        conn.execute("UPDATE ruleset SET state = 'retired', retired_at = ? WHERE state = 'active'", (now,))
        conn.execute("UPDATE ruleset SET state = 'active', activated_at = ? WHERE id = ?", (now, ruleset_id))
    return _need(conn, ruleset_id)


def reactivate(conn: sqlite3.Connection, ruleset_id: int) -> RulesetInfo:
    """Put a retired ruleset back as the active one and retire the one that was, in one transaction. Its snapshot is
    never edited, so this is a pointer swap; it is checked as `activate` checks a draft."""
    with transaction(conn):
        info = _need(conn, ruleset_id)
        if info.state != "retired":
            raise NotRetired(f"ruleset v{info.version} is {info.state}; only a retired one is put back")
        if load(conn, ruleset_id).checksum() != info.checksum:
            raise InvalidRuleset(f"ruleset v{info.version} no longer matches its checksum")
        now = utc_now()
        conn.execute("UPDATE ruleset SET state = 'retired', retired_at = ? WHERE state = 'active'", (now,))
        conn.execute("UPDATE ruleset SET state = 'active', retired_at = NULL, activated_at = ? WHERE id = ?", (now, ruleset_id))
    return _need(conn, ruleset_id)


def rule_ids(conn: sqlite3.Connection, ruleset_id: int) -> dict[str, int]:
    """This snapshot's id for each rule ref: what a change log points at."""
    return {ref: rid for ref, rid in conn.execute("SELECT ref, id FROM ruleset_rule WHERE ruleset_id = ?", (ruleset_id,))}


# runs


@dataclass(frozen=True)
class Run:
    id: int
    kind: str  # dry_run | apply | undo
    state: str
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
    summary_json: str | None
    error: str | None
    created_at: str
    started_at: str | None
    finished_at: str | None
    expires_at: str | None


@dataclass(frozen=True)
class Change:
    txn_id: int
    before_key: str | None
    before_source: str
    after_key: str | None
    after_source: str
    rule_id: int | None
    via: str  # rule | refund | confirmed_transfer | none
    rule_ref: str | None = None  # the rule's name, filled in when a log is read; not stored with the change


_RUN = ("id, kind, state, ruleset_id, from_ruleset_id, dry_run_id, undoes_run_id, cursor_txn_id, aggregate_only, rows_seen,"
        " rows_changed, skipped_manual, stale, summary_json, error, created_at, started_at, finished_at, expires_at")


def _run(r: tuple[object, ...]) -> Run:
    return Run(*r[:8], bool(r[8]), *r[9:])  # type: ignore[arg-type]


def get_run(conn: sqlite3.Connection, run_id: int) -> Run | None:
    row = conn.execute(f"SELECT {_RUN} FROM rule_run WHERE id = ?", (run_id,)).fetchone()
    return _run(row) if row else None


def active_run(conn: sqlite3.Connection) -> Run | None:
    """The apply or undo that is pending or running, if any."""
    row = conn.execute(f"SELECT {_RUN} FROM rule_run WHERE active_slot = 1").fetchone()
    return _run(row) if row else None


def unfinished_runs(conn: sqlite3.Connection) -> list[Run]:
    """Runs that are pending or running, oldest first: after a restart, the ones nothing is working on."""
    return [_run(r) for r in conn.execute(f"SELECT {_RUN} FROM rule_run WHERE state IN ('pending', 'running') ORDER BY id")]


def undo_runs_of(conn: sqlite3.Connection, run_id: int) -> list[Run]:
    """The undos of an apply, newest first."""
    return [_run(r) for r in conn.execute(f"SELECT {_RUN} FROM rule_run WHERE undoes_run_id = ? ORDER BY id DESC", (run_id,))]


def list_runs(conn: sqlite3.Connection, limit: int = 50) -> list[Run]:
    """Newest first."""
    return [_run(r) for r in conn.execute(f"SELECT {_RUN} FROM rule_run ORDER BY id DESC LIMIT ?", (limit,))]


def _slot(kind: str, state: str) -> int | None:
    return 1 if kind != "dry_run" and state in ("pending", "running") else None


def _is_slot_clash(e: sqlite3.IntegrityError) -> bool:
    return "rule_run.active_slot" in str(e)


def create_run(conn: sqlite3.Connection, kind: str, ruleset_id: int, *, from_ruleset_id: int | None = None,
               dry_run_id: int | None = None, undoes_run_id: int | None = None, expires_at: str | None = None,
               aggregate_only: bool = False) -> int:
    """A new pending run. An apply or an undo takes the one slot, so a second one is refused (RunBusy) while it is
    pending or running; a dry run does not."""
    if kind not in RUN_KINDS:
        raise ValueError(f"kind must be one of {', '.join(RUN_KINDS)}")
    if (kind == "undo") != (undoes_run_id is not None):
        raise ValueError("an undo names the run it undoes, and nothing else does")
    if dry_run_id is not None and kind != "apply":
        raise ValueError("only an apply follows a dry run")
    try:
        rid = conn.execute(
            "INSERT INTO rule_run (kind, state, ruleset_id, from_ruleset_id, dry_run_id, undoes_run_id, aggregate_only,"
            " active_slot, created_at, expires_at) VALUES (?, 'pending', ?, ?, ?, ?, ?, ?, ?, ?)",
            (kind, ruleset_id, from_ruleset_id, dry_run_id, undoes_run_id, int(aggregate_only), _slot(kind, "pending"),
             utc_now(), expires_at)).lastrowid
    except sqlite3.IntegrityError as e:
        if _is_slot_clash(e):
            raise RunBusy("another apply or undo is pending or running") from e
        raise
    assert rid is not None
    return rid


def transition(conn: sqlite3.Connection, run_id: int, to: str, *, error: str | None = None,
               summary_json: str | None = None) -> Run:
    """Move a run to `to` if the state machine allows it, keeping the slot, the times and the error in step. Resuming a
    failed or cancelled run takes the slot again, which fails with RunBusy if another run holds it."""
    with transaction(conn):
        run = get_run(conn, run_id)
        if run is None:
            raise BadRunState(f"no run {run_id}")
        if to not in _NEXT.get(run.state, frozenset()):
            raise BadRunState(f"run {run_id} is {run.state}; it cannot become {to}")
        if to in ("undone", "partially_undone") and run.kind != "apply":
            raise BadRunState(f"only an apply is undone, and run {run_id} is a {run.kind}")
        now = utc_now()
        try:
            conn.execute(
                "UPDATE rule_run SET state = ?, active_slot = ?, started_at = COALESCE(started_at, ?), finished_at = ?,"
                " error = ?, summary_json = COALESCE(?, summary_json) WHERE id = ? AND state = ?",
                (to, _slot(run.kind, to), now if to == "running" else None,
                 now if to in ("completed", "failed", "cancelled") else (None if to == "running" else run.finished_at),
                 error if to == "failed" else None, summary_json, run_id, run.state))
        except sqlite3.IntegrityError as e:
            if _is_slot_clash(e):
                raise RunBusy("another apply or undo is pending or running") from e
            raise
    done = get_run(conn, run_id)
    assert done is not None
    return done


def record_chunk(conn: sqlite3.Connection, run_id: int, changes: Sequence[Change], *, cursor_txn_id: int, seen: int,
                 skipped_manual: int = 0, stale: int = 0, changed: int | None = None) -> Run:
    """One chunk of a run: its change log, the cursor and the counts, all in one transaction, so the log always matches
    the work that was done. The run must be running and the cursor never moves back. `changed` is the number of rows the
    chunk changed when that is not `len(changes)` (a preview that keeps no rows)."""
    with transaction(conn):
        moved = conn.execute(
            "UPDATE rule_run SET cursor_txn_id = ?, rows_seen = rows_seen + ?, rows_changed = rows_changed + ?,"
            " skipped_manual = skipped_manual + ?, stale = stale + ? WHERE id = ? AND state = 'running'"
            " AND COALESCE(cursor_txn_id, 0) <= ?",
            (cursor_txn_id, seen, len(changes) if changed is None else changed, skipped_manual, stale, run_id,
             cursor_txn_id)).rowcount
        if not moved:
            raise BadRunState(f"run {run_id} is not running, or the cursor {cursor_txn_id} is behind where it was")
        conn.executemany(
            "INSERT INTO rule_run_change (run_id, txn_id, before_key, before_source, after_key, after_source, rule_id, via)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [(run_id, c.txn_id, c.before_key, c.before_source, c.after_key, c.after_source, c.rule_id, c.via)
             for c in changes])
    run = get_run(conn, run_id)
    assert run is not None
    return run


def changes(conn: sqlite3.Connection, run_id: int, *, after_txn_id: int = 0, limit: int = 1000) -> list[Change]:
    """A run's change log by row id, `limit` entries after `after_txn_id`, each with the name of the rule that decided it."""
    return [Change(*r) for r in conn.execute(
        "SELECT c.txn_id, c.before_key, c.before_source, c.after_key, c.after_source, c.rule_id, c.via, r.ref"
        " FROM rule_run_change c LEFT JOIN ruleset_rule r ON r.id = c.rule_id"
        " WHERE c.run_id = ? AND c.txn_id > ? ORDER BY c.txn_id LIMIT ?", (run_id, after_txn_id, limit))]


def unmatched_changes(conn: sqlite3.Connection, run_id: int, other_run_id: int, limit: int = 1000) -> list[int]:
    """Row ids in one run's log and not in another's, by id: the rows an undo left alone are those in the apply's log
    and not in the undo's."""
    return [r[0] for r in conn.execute(
        "SELECT txn_id FROM rule_run_change WHERE run_id = ? AND txn_id NOT IN"
        " (SELECT txn_id FROM rule_run_change WHERE run_id = ?) ORDER BY txn_id LIMIT ?", (run_id, other_run_id, limit))]


def count_changes(conn: sqlite3.Connection, run_id: int) -> int:
    return conn.execute("SELECT count(*) FROM rule_run_change WHERE run_id = ?", (run_id,)).fetchone()[0]


def delete_changes(conn: sqlite3.Connection, run_id: int) -> int:
    """Prune a run's change log; the run stays. Returns how many entries went."""
    return conn.execute("DELETE FROM rule_run_change WHERE run_id = ?", (run_id,)).rowcount


def delete_run(conn: sqlite3.Connection, run_id: int) -> None:
    """Remove a preview and its proposals. An apply that followed it keeps it (InUse); an apply or undo is never deleted."""
    with transaction(conn):
        run = get_run(conn, run_id)
        if run is None or run.kind != "dry_run":
            raise BadRunState(f"run {run_id} is not a preview")
        try:
            conn.execute("DELETE FROM rule_run WHERE id = ?", (run_id,))
        except sqlite3.IntegrityError as e:
            raise InUse(f"an apply follows preview {run_id}") from e


def make_aggregate_only(conn: sqlite3.Connection, run_id: int) -> Run:
    """A running preview that has grown too large to keep row by row: drop the proposals and keep counting. The counts
    already made stay."""
    with transaction(conn):
        run = get_run(conn, run_id)
        if run is None or run.kind != "dry_run" or run.state != "running":
            raise BadRunState(f"run {run_id} is not a running preview")
        delete_changes(conn, run_id)
        conn.execute("UPDATE rule_run SET aggregate_only = 1 WHERE id = ?", (run_id,))
    done = get_run(conn, run_id)
    assert done is not None
    return done
