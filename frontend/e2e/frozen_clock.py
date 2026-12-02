"""Freeze the scratch server's clock for the Playwright specs; production code is not touched.

The browser clock is fixed by fixtures.ts. The server reads its own clock for "today" (Recurring states,
report periods) and for what it stamps (import and job times), so without this the same data renders
differently on another day. The app exposes each clock as a replaceable function (the backend tests
replace them the same way). The replacement moves a microsecond per call so stamps stay unique and ordered.
"""
from __future__ import annotations

import itertools
import sys
import threading
from datetime import UTC, date, datetime, timedelta

# 10:00 at +05:30, the instant fixtures.ts gives the browser.
FIXED_NOW = datetime(2026, 11, 30, 4, 30, 0, tzinfo=UTC)
FIXED_TODAY = date(2026, 11, 30)

_lock = threading.Lock()
_ticks = itertools.count()


def _now() -> datetime:
    with _lock:
        return FIXED_NOW + timedelta(microseconds=next(_ticks))


def install() -> None:
    """Call after `app.main` is imported and before the server starts."""
    from app.repo import db
    from app.services import auth, jobs, preview, recurring, reports, rules_apply

    original = db.utc_now

    def utc_now() -> str:
        return _now().isoformat()

    for module in list(sys.modules.values()):
        if module is not None and getattr(module, "utc_now", None) is original:
            setattr(module, "utc_now", utc_now)

    auth.clock = _now
    rules_apply._now = _now
    jobs.Clock.now = lambda self: _now()
    recurring.today = lambda: FIXED_TODAY
    reports.today = lambda: FIXED_TODAY
    preview.today_iso = lambda: FIXED_TODAY.isoformat()
