"""The categories and rules in force: categories.yaml in `legacy` and `shadow` mode, the active stored ruleset in `db`.

This is the one place that decides which. Everything that gives a row a category, or reads what a category is (reports,
filters, the export), asks here, so the file is not read in `db` mode."""

import logging
from dataclasses import dataclass

from app import categorize
from app.categorize import Categories, Category
from app.narration import Narration
from app.repo import rules as repo
from app.repo.db import Connection
from app.rules.engine import Engine, compile_rules
from app.rules.facts import build_facts
from app.rules.ruleset import RuleSet
from app.services import rules_mode

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Active:
    categories: Categories  # what a key means: label, kind, left out of spend, the refund category
    engine: Engine | None = None  # the stored ruleset's rules; None when the file's rules decide

    def classify(self, n: Narration, direction: str, amount_paise: int, account_id: int,
                 txn_date: str) -> tuple[str | None, str]:
        """(category key, 'rule') for a row, or (None, 'none') when no rule matches. A row set by hand never gets here."""
        if self.engine is None:
            return categorize.categorize(n, direction, self.categories)
        d = self.engine.classify(build_facts(n, direction, amount_paise, account_id, txn_date))
        return d.key, d.source

    def confirmed_transfer_category(self, key: str | None) -> str | None:
        """The category for a leg of a confirmed transfer that the rules gave `key`."""
        if self.engine is None:
            return categorize.confirmed_transfer_category(key, self.categories)
        return self.engine.confirmed_transfer_category(key)


def of(rules: "Active | Categories") -> Active:
    """The file's rules for categories already in hand (a reload, a test); an Active as it is."""
    return rules if isinstance(rules, Active) else Active(rules)


def _categories(rs: RuleSet) -> Categories:
    return Categories(tuple(Category(c.key, c.label, c.kind, exclude_from_spend=c.exclude_from_spend) for c in rs.categories),
                      rs.refund_category)


# Keyed by checksum, which names the content: two databases, or a ruleset replaced under a running app, cannot collide.
_stored: dict[str, Active] = {}
_KEPT = 8
_said = False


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


def current(conn: Connection) -> Active:
    """What categorises now. In `db` mode with no active ruleset (a restored older backup) the file's rules run, and the
    log says so once: no rows would be categorised otherwise."""
    global _said
    if rules_mode.mode(conn) != "db":
        return Active(categorize.active_categories())
    got = _from_database(conn)
    if got is not None:
        _said = False
        return got
    if not _said:
        log.error("rules engine is db but there is no active ruleset; categories.yaml is used until one is stored "
                  "(python -m app.tools.rules_import)")
        _said = True
    return Active(categorize.active_categories())


def categories(conn: Connection) -> Categories:
    return current(conn).categories
