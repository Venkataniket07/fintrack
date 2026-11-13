"""Recurring series: the detector run over the stored rows, and the user's decisions on what
it finds. The detector only suggests. A series the user confirmed or dismissed is never suggested again, nor is any
row that is in one; a confirmed series takes the new rows that fit it. Due dates, missed payments and drift are
worked out when asked, from the rows, and stored nowhere."""

import logging
from dataclasses import dataclass
from datetime import date

from app import coverage
from app.categorize import active_categories
from app.recurring import (MISSED, AmountGroup, Occurrence, Reason, Row, changing_amount_groups, detect, occurrences, score,
                           timing)
from app.repo import recurring as repo
from app.repo.db import Connection, transaction
from app.repo.recurring import Saved, SeriesRow
from app.services import counterparties, history, imports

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
    missed: int  # payments that were due since the last one, grace included; `expected` says which are really missed
    drift_paise: int | None  # the newest other amount paid since, minus the expected one
    drift_date: str | None
    expected: tuple[Occurrence, ...]  # the last payment and each expected one after it; empty when there is none
    score: int | None = None  # how much it looks like a real recurring payment, 0 to 100; None when it has no rows
    reasons: tuple[Reason, ...] = ()
    invest: bool = False  # most of its rows are in an investment category (a SIP)


def today() -> date:
    return date.today()


def _ranges(conn: Connection) -> dict[int, tuple[coverage.Range, ...]]:
    return {c.account_id: c.ranges for c in history.account_coverage(conn)}


def _invests(counts: dict[str | None, int]) -> bool:
    """Most rows are in an investment category that the totals do not leave out."""
    cats = active_categories()
    invested = sum(n for key, n in counts.items()
                   if key is not None and (c := cats.get(key)) is not None and c.kind == "investment"
                   and not c.exclude_from_spend)
    return invested * 2 > sum(counts.values())


def _view(conn: Connection, s: SeriesRow, now: date, ranges: dict[int, tuple[coverage.Range, ...]],
          counts: dict[str | None, int]) -> SeriesView:
    if s.status == "dismissed" or s.last_date is None or s.first_date is None:
        return SeriesView(s, None, 0, None, None, ())
    other = repo.latest_other(conn, s)
    paid = max(s.last_date, other.txn_date) if other else s.last_date  # a payment at a new amount was still made
    t = timing(paid, s.cadence, s.due_day, now)
    drift = other.amount_paise - s.expected_amount_paise if other else None
    states = tuple(occurrences(paid, s.cadence, s.due_day, now, ranges.get(s.account_id, ())))
    total, reasons = score(s.cadence, s.due_day, s.occurrences, s.first_date, s.last_date)
    return SeriesView(s, t.next_due if t else None, t.missed if t else 0, drift, other.txn_date if other else None, states,
                      total, reasons, _invests(counts))


def listing(conn: Connection, status: str | None = None, limit: int | None = None, offset: int = 0) -> list[SeriesView]:
    """The series, suggestions first; `limit` and `offset` take a page of them, and only those are worked out."""
    now, ranges, counts = today(), _ranges(conn), repo.category_counts(conn)
    series = repo.list_series(conn, status)
    page = series[offset:] if limit is None else series[offset:offset + limit]
    return [_view(conn, s, now, ranges, counts.get(s.id, {})) for s in page]


def total(conn: Connection, status: str | None = None) -> int:
    """How many series there are in all, for a page of `listing`."""
    return repo.count_live(conn, status)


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
    return _view(conn, s, today(), _ranges(conn), repo.category_counts(conn, series_id).get(series_id, {}))


def run_detector(conn: Connection) -> Saved:
    """Add the rows that fit a confirmed series to it, then make the suggested series match the rows now. Safe to
    run again: a series already suggested keeps its id, and one the rows no longer support is dropped. Never
    confirms."""
    repo.attach_to_confirmed(conn)
    decided, taken = repo.decided_keys(conn), repo.decided_txn_ids(conn)
    fresh = [s for s in detect(repo.candidate_rows(conn)) if s.key not in decided and taken.isdisjoint(s.txn_ids)]
    return repo.save_suggestions(conn, fresh)


def after_import(conn: Connection, import_id: int) -> bool:
    """Post-import hook. A failure is logged and does not hide the import that triggered it; False says it failed."""
    return _quietly(conn, "import")


def after_undo(conn: Connection, import_id: int) -> bool:
    """Post-undo hook: rows are gone, so a suggestion may have lost its support."""
    return _quietly(conn, "undo")


def _quietly(conn: Connection, after: str) -> bool:
    try:
        run_detector(conn)
    except Exception:
        log.exception("recurring detector failed after an %s", after)
        return False
    return True


# A series needs each row's party, so the counterparty hook must run first; importing it registered that hook.
assert counterparties.after_import in imports.POST_IMPORT_HOOKS
for _hooks, _hook in ((imports.POST_IMPORT_HOOKS, after_import), (imports.POST_UNDO_HOOKS, after_undo)):
    if _hook not in _hooks:
        _hooks.append(_hook)


@dataclass(frozen=True)
class MissedCheck:
    shown: int  # series the page shows as missed
    unchecked: int  # of those, series whose every missed payment fell where no statement covers the dates


def missed_check(conn: Connection) -> MissedCheck:
    """How many "missed" series are really unknown: a payment can only be called missed if a statement covers
    every day it could have fallen on."""
    shown = unchecked = 0
    for v in listing(conn):
        if not v.missed or v.series.last_date is None:
            continue
        shown += 1
        if all(o.state != MISSED for o in v.expected):
            unchecked += 1
    return MissedCheck(shown, unchecked)


def possible_misses(conn: Connection) -> list[AmountGroup]:
    """Payments to one payee that repeat with an amount that changes and are in no series."""
    taken = repo.series_txn_ids(conn)
    rows: list[Row] = [r for r in repo.candidate_rows(conn) if r.id not in taken]
    return changing_amount_groups(rows)
