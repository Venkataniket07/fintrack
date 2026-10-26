"""Recurring series (tasks 11.1 and 11.2): the detector run over the stored rows, and the user's decisions on what
it finds. The detector only suggests. A series the user confirmed or dismissed is never suggested again, nor is any
row that is in one; a confirmed series takes the new rows that fit it. Due dates, missed payments and drift are
worked out when asked, from the rows, and stored nowhere."""

import logging
from dataclasses import dataclass
from datetime import date

from app.recurring import detect, timing
from app.repo import recurring as repo
from app.repo.db import Connection, transaction
from app.repo.recurring import Saved, SeriesRow
from app.services import counterparties, imports

log = logging.getLogger(__name__)


class SeriesError(Exception):
    """The message is shown to the user; `code` lets the UI react and `status` is the HTTP status."""
    code = "series_error"
    status = 400


class UnknownSeries(SeriesError):
    code = "unknown_series"
    status = 404


@dataclass(frozen=True)
class SeriesView:
    series: SeriesRow
    next_due: str | None  # None for a dismissed series, or one with no rows left
    missed: int  # payments that were due since the last one, grace included
    drift_paise: int | None  # the newest other amount paid since, minus the expected one
    drift_date: str | None


def today() -> date:
    return date.today()


def _view(conn: Connection, s: SeriesRow, now: date) -> SeriesView:
    if s.status == "dismissed" or s.last_date is None:
        return SeriesView(s, None, 0, None, None)
    other = repo.latest_other(conn, s)
    paid = max(s.last_date, other.txn_date) if other else s.last_date  # a payment at a new amount was still made
    t = timing(paid, s.cadence, s.due_day, now)
    drift = other.amount_paise - s.expected_amount_paise if other else None
    return SeriesView(s, t.next_due if t else None, t.missed if t else 0, drift, other.txn_date if other else None)


def listing(conn: Connection, status: str | None = None) -> list[SeriesView]:
    now = today()
    return [_view(conn, s, now) for s in repo.list_series(conn, status)]


def decide(conn: Connection, series_id: int, status: str) -> SeriesView:
    """Confirm or dismiss a series. Deciding it again the same way changes nothing; a dismissed series may be
    confirmed after all, and a confirmed one dismissed. Its rows stay in it either way."""
    assert status in ("confirmed", "dismissed")
    s = repo.get_series(conn, series_id)
    if s is None:
        raise UnknownSeries("That recurring payment no longer exists.")
    if s.status != status:
        with transaction(conn):
            repo.set_status(conn, series_id, status)
    s = repo.get_series(conn, series_id)
    assert s is not None
    return _view(conn, s, today())


def run_detector(conn: Connection) -> Saved:
    """Add the rows that fit a confirmed series to it, then make the suggested series match the rows now. Safe to
    run again: a series already suggested keeps its id, and one the rows no longer support is dropped. Never
    confirms."""
    repo.attach_to_confirmed(conn)
    decided, taken = repo.decided_keys(conn), repo.decided_txn_ids(conn)
    fresh = [s for s in detect(repo.candidate_rows(conn)) if s.key not in decided and taken.isdisjoint(s.txn_ids)]
    return repo.save_suggestions(conn, fresh)


def after_import(conn: Connection, import_id: int) -> None:
    """Post-import hook. A failure is logged and does not hide the import that triggered it."""
    _quietly(conn, "import")


def after_undo(conn: Connection, import_id: int) -> None:
    """Post-undo hook: rows are gone, so a suggestion may have lost its support."""
    _quietly(conn, "undo")


def _quietly(conn: Connection, after: str) -> None:
    try:
        run_detector(conn)
    except Exception:
        log.exception("recurring detector failed after an %s", after)


# A series needs each row's party, so the counterparty hook must run first; importing it registered that hook.
assert counterparties.after_import in imports.POST_IMPORT_HOOKS
for _hooks, _hook in ((imports.POST_IMPORT_HOOKS, after_import), (imports.POST_UNDO_HOOKS, after_undo)):
    if _hook not in _hooks:
        _hooks.append(_hook)
