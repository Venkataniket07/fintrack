"""Applying categories to stored rows: re-running the rules and reloading categories.yaml."""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from app import categorize
from app.categorize import Categories
from app.narration import Narration, parse
from app.repo.db import Connection
from app.repo.transactions import (
    CategoryUpdate, Transaction, get_transactions, list_transactions, set_categories, set_rule_category)
from app.repo.transfers import confirmed_leg_ids, is_confirmed_leg, self_transfer_ids_outside_confirmed
from app.services import active_rules, rules_mode
from app.services.active_rules import Active
from app.services.rules_shadow import Shadow, ShadowReport


@dataclass(frozen=True)
class Recategorized:
    rows: int  # rows looked at
    changed: int  # rows whose channel or category changed
    manual: int  # rows categorised by hand, whose category was kept
    unknown_key: int  # of those, rows whose category is not in the categories: kept, but in no total
    shadow: ShadowReport | None = None  # the stored ruleset compared with this run's results, when that is switched on


def _classify(rules: Active, t: Transaction, n: Narration) -> tuple[str | None, str]:
    return rules.classify(n, t.direction, t.amount_paise, t.account_id, t.txn_date)


def recategorize(conn: Connection, cats: Categories) -> Recategorized:
    """Run the file's rules, `cats`, over every row. A manual category is never replaced."""
    txns = list_transactions(conn)
    legs = confirmed_leg_ids(conn)
    shadow = Shadow(conn, cats) if rules_mode.mode(conn) == "shadow" else None
    updates: list[CategoryUpdate] = []
    manual = unknown_key = 0
    for t in txns:
        n = parse(t.narration)
        if t.category_source == "manual":
            manual += 1
            unknown_key += t.category_key is not None and cats.get(t.category_key) is None
            if n.channel != t.channel:  # set_categories keeps the manual category, only the channel changes
                updates.append(CategoryUpdate(t.id, n.channel, None, "none"))
            continue
        key, source = categorize.categorize(n, t.direction, cats)
        if t.id in legs and (own := categorize.confirmed_transfer_category(key, cats)) != key:
            key, source = own, "rule"
        if shadow:
            shadow.check(t, n, key, source, t.id in legs)
        if (n.channel, key, source) != (t.channel, t.category_key, t.category_source):
            updates.append(CategoryUpdate(t.id, n.channel, key, source))
    set_categories(conn, updates)
    return Recategorized(len(txns), len(updates), manual, unknown_key, shadow.report() if shadow else None)


def back_to_rules(conn: Connection, t: Transaction, rules: Active | Categories) -> bool:
    """Take back the user's category on one row: it gets what the rules say now, as a rules run would give it. False when
    the category was not the user's."""
    if t.category_source != "manual":
        return False
    rules = active_rules.of(rules)
    n = parse(t.narration)
    key, source = _classify(rules, t, n)
    if is_confirmed_leg(conn, t.id) and (own := rules.confirmed_transfer_category(key)) != key:
        key, source = own, "rule"
    return set_rule_category(conn, t.id, n.channel, key, source)


def mark_confirmed_transfer(conn: Connection, txn_ids: Sequence[int], rules: Active | Categories) -> None:
    """Rows that have just become legs of a confirmed transfer: Self transfer, unless a category was chosen by hand
    or a rule that knows more than "Fund transfers" gave one."""
    rules = active_rules.of(rules)
    updates = [CategoryUpdate(t.id, t.channel, own, "rule") for t in get_transactions(conn, txn_ids).values()
               if t.category_source != "manual"
               and (own := rules.confirmed_transfer_category(t.category_key)) != t.category_key]
    set_categories(conn, updates)


def release_confirmed_transfer(conn: Connection, txn_ids: Sequence[int], rules: Active | Categories) -> None:
    """Rows that are no longer legs of a confirmed transfer: those the transfer made Self transfer go back to what
    the rules say. A Self transfer the user chose is theirs and stays."""
    rules = active_rules.of(rules)
    updates: list[CategoryUpdate] = []
    for t in get_transactions(conn, txn_ids).values():
        if t.category_key == categorize.SELF_TRANSFER and t.category_source == "rule":
            n = parse(t.narration)
            updates.append(CategoryUpdate(t.id, n.channel, *_classify(rules, t, n)))
    set_categories(conn, updates)


def release_unlinked_transfers(conn: Connection, rules: Active | Categories) -> None:
    """Rows a confirmed transfer made Self transfer that are in no confirmed transfer any more, because an undo removed
    the link with the other row."""
    release_confirmed_transfer(conn, self_transfer_ids_outside_confirmed(conn, categorize.SELF_TRANSFER), rules)


class CategoriesError(Exception):
    """`code`: use_rules_page."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def reload_categories(conn: Connection, path: Path | None = None) -> tuple[Categories, Recategorized]:
    """Read categories.yaml again and re-run the rules. A bad file raises CategoryFileError and the
    categories in force stay as they were. In `db` mode the file is not the rules, so this is refused."""
    if rules_mode.mode(conn) == "db":
        raise CategoriesError("use_rules_page", "The rules are stored in the database now. Change them on the Rules page "
                                                 "(categories.yaml is no longer read).")
    cats = categorize.load_categories(path)
    result = recategorize(conn, cats)
    categorize.set_active(cats)
    return cats, result
