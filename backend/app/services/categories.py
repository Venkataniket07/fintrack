"""Giving stored rows a category by the rules in force: a row handed back to the rules, and the rows of a confirmed transfer."""

from collections.abc import Sequence

from app import categorize
from app.narration import Narration, parse
from app.repo.db import Connection
from app.repo.transactions import (
    CategoryUpdate, Transaction, get_transactions, set_categories, set_rule_category)
from app.repo.transfers import is_confirmed_leg, self_transfer_ids_outside_confirmed
from app.services.active_rules import Active


def _classify(rules: Active, t: Transaction, n: Narration) -> tuple[str | None, str]:
    return rules.classify(n, t.direction, t.amount_paise, t.account_id, t.txn_date)


def back_to_rules(conn: Connection, t: Transaction, rules: Active) -> bool:
    """Take back the user's category on one row: it gets what the rules say now, as an apply would give it. False when
    the category was not the user's."""
    if t.category_source != "manual":
        return False
    n = parse(t.narration)
    key, source = _classify(rules, t, n)
    if is_confirmed_leg(conn, t.id) and (own := rules.confirmed_transfer_category(key)) != key:
        key, source = own, "rule"
    return set_rule_category(conn, t.id, n.channel, key, source)


def mark_confirmed_transfer(conn: Connection, txn_ids: Sequence[int], rules: Active) -> None:
    """Rows that have just become legs of a confirmed transfer: Self transfer, unless a category was chosen by hand
    or a rule that knows more than "Fund transfers" gave one."""
    updates = [CategoryUpdate(t.id, t.channel, own, "rule") for t in get_transactions(conn, txn_ids).values()
               if t.category_source != "manual"
               and (own := rules.confirmed_transfer_category(t.category_key)) != t.category_key]
    set_categories(conn, updates)


def release_confirmed_transfer(conn: Connection, txn_ids: Sequence[int], rules: Active) -> None:
    """Rows that are no longer legs of a confirmed transfer: those the transfer made Self transfer go back to what
    the rules say. A Self transfer the user chose is theirs and stays."""
    updates: list[CategoryUpdate] = []
    for t in get_transactions(conn, txn_ids).values():
        if t.category_key == categorize.SELF_TRANSFER and t.category_source == "rule":
            n = parse(t.narration)
            updates.append(CategoryUpdate(t.id, n.channel, *_classify(rules, t, n)))
    set_categories(conn, updates)


def release_unlinked_transfers(conn: Connection, rules: Active) -> None:
    """Rows a confirmed transfer made Self transfer that are in no confirmed transfer any more, because an undo removed
    the link with the other row."""
    release_confirmed_transfer(conn, self_transfer_ids_outside_confirmed(conn, categorize.SELF_TRANSFER), rules)
