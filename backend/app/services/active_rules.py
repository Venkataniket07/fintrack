"""The categories and rules in force: the active stored ruleset.

Everything that gives a row a category, or reads what a category is (reports, filters, the export), asks here. A database
with no ruleset (a new one, one restored from an older backup, or one just erased) is given the shipped default first."""

import sqlite3
from dataclasses import dataclass

from app import categorize
from app.categorize import Categories, Category
from app.narration import Narration
from app.repo import rules as repo
from app.repo.db import Connection
from app.rules.engine import Engine, compile_rules
from app.rules.facts import build_facts
from app.rules.legacy import ruleset_from_categories
from app.rules.ruleset import RuleSet
from app.services import rules_seed


@dataclass(frozen=True)
class Active:
    categories: Categories  # what a key means: label, kind, left out of spend, the refund category
    engine: Engine  # the stored ruleset's rules

    def classify(self, n: Narration, direction: str, amount_paise: int, account_id: int,
                 txn_date: str) -> tuple[str | None, str]:
        """(category key, 'rule') for a row, or (None, 'none') when no rule matches. A row set by hand never gets here."""
        d = self.engine.classify(build_facts(n, direction, amount_paise, account_id, txn_date))
        return d.key, d.source

    def confirmed_transfer_category(self, key: str | None) -> str | None:
        """The category for a leg of a confirmed transfer that the rules gave `key`."""
        return self.engine.confirmed_transfer_category(key)


def _categories(rs: RuleSet) -> Categories:
    return Categories(tuple(Category(c.key, c.label, c.kind, exclude_from_spend=c.exclude_from_spend) for c in rs.categories),
                      rs.refund_category)


# Keyed by checksum, which names the content: two databases, or a ruleset replaced under a running app, cannot collide.
_stored: dict[str, Active] = {}
_KEPT = 8


def _from_database(conn: Connection) -> Active | None:
    info = repo.active_info(conn)
    if info is None:
        return None
    got = _stored.get(info.checksum)
    if got is None:
        rs = repo.load(conn, info.id)
        got = Active(_categories(rs), compile_rules(rs))
        if len(_stored) >= _KEPT:
            _stored.clear()
        _stored[info.checksum] = got
    return got


def _default() -> Active:
    """The shipped default, in memory and stored nowhere, for a connection that cannot write (the measure tool reads a copy
    of the database that way)."""
    rs = ruleset_from_categories(categorize.load_categories())
    got = _stored.get(rs.checksum())
    if got is None:
        got = _stored[rs.checksum()] = Active(_categories(rs), compile_rules(rs))
    return got


def current(conn: Connection) -> Active:
    """What categorises now. One read of the active row per call, so an activation or an undo is in force at once."""
    got = _from_database(conn)
    if got is None:
        try:
            rules_seed.ensure_seeded(conn)
        except sqlite3.OperationalError as e:
            if "readonly" not in str(e):
                raise
            return _default()
        got = _from_database(conn)
        assert got is not None
    return got


def categories(conn: Connection) -> Categories:
    return current(conn).categories
