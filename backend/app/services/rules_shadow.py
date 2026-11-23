"""The stored ruleset run beside categories.yaml, to learn whether the two ever disagree before one replaces the other.

It decides nothing and writes nothing: a rules run takes the legacy engine's result, this only compares. What it keeps
and logs are counts and category keys, never a narration, an amount or a name. Whatever goes wrong here is logged and
the run carries on as it would without it."""

import logging
import time
from collections import Counter
from dataclasses import dataclass

from app.categorize import Categories
from app.narration import Narration
from app.repo import rules as repo
from app.repo.db import Connection
from app.repo.transactions import Transaction
from app.rules.engine import Engine, compile_rules
from app.rules.facts import build_facts
from app.rules.legacy import ruleset_from_categories

log = logging.getLogger(__name__)
_TOP = 5  # the most common differing pairs that are logged


@dataclass(frozen=True)
class ShadowReport:
    status: str  # compared | no_ruleset | failed
    rows: int = 0  # rows compared (a row set by hand is never compared)
    diverged: int = 0
    in_sync: bool = True  # the active ruleset is what the categories now in force translate to
    seconds: float = 0.0  # spent in the stored ruleset's evaluation
    differing: tuple[tuple[str, str, int], ...] = ()  # (legacy key, stored ruleset's key, rows), most common first


class Shadow:
    def __init__(self, conn: Connection, cats: Categories) -> None:
        self._engine: Engine | None = None
        self._failed = False
        self._in_sync = True
        self._rows = self._diverged = 0
        self._seconds = 0.0
        self._pairs: Counter[tuple[str, str]] = Counter()
        try:
            active = repo.load_active(conn)
            if active is not None:
                info, ruleset = active
                self._engine = compile_rules(ruleset)
                self._in_sync = ruleset_from_categories(cats).checksum() == info.checksum
        except Exception:
            log.exception("rules shadow: the stored ruleset could not be loaded; categorising is not affected")
            self._failed = True

    def check(self, t: Transaction, n: Narration, key: str | None, source: str, confirmed: bool) -> None:
        """Compare what the legacy engine settled on for `t` (including the Self transfer of a confirmed leg) with what
        the stored ruleset would."""
        if self._engine is None:
            return
        started = time.perf_counter()
        try:
            facts = build_facts(n, t.direction, t.amount_paise, t.account_id, t.txn_date)
            d = self._engine.propose(facts, key, source, confirmed_transfer=confirmed)
        except Exception:
            log.exception("rules shadow: a row could not be compared; the comparison is stopped")
            self._engine, self._failed = None, True
            return
        finally:
            self._seconds += time.perf_counter() - started
        self._rows += 1
        if d is not None:
            self._diverged += 1
            self._pairs[(key or "none", d.key or "none")] += 1

    def report(self) -> ShadowReport:
        if self._failed:
            return ShadowReport("failed")
        if self._engine is None:
            log.info("rules shadow: no ruleset is stored yet; run app.tools.rules_import")
            return ShadowReport("no_ruleset")
        out = ShadowReport("compared", self._rows, self._diverged, self._in_sync, self._seconds,
                           tuple((a, b, n) for (a, b), n in self._pairs.most_common(_TOP)))
        stale = "" if out.in_sync else " (the active ruleset is not the translation of the categories in force: run app.tools.rules_import)"
        pairs = "".join(f"; {a}->{b}: {n}" for a, b, n in out.differing)
        log.log(logging.INFO if out.diverged == 0 and out.in_sync else logging.WARNING,
                "rules shadow: %d rows compared, %d differ%s%s; %.3f s in the stored rules",
                out.rows, out.diverged, stale, pairs, out.seconds)
        return out
