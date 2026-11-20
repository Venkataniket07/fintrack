"""Applying categories to stored rows: re-running the rules and reloading categories.yaml."""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from app import categorize
from app.categorize import Categories
from app.narration import parse
from app.repo.db import Connection
from app.repo.transactions import CategoryUpdate, get_transactions, list_transactions, set_categories
from app.repo.transfers import confirmed_leg_ids


@dataclass(frozen=True)
class Recategorized:
    rows: int  # rows looked at
    changed: int  # rows whose channel or category changed
    manual: int  # rows categorised by hand, whose category was kept
    unknown_key: int  # of those, rows whose category is not in the categories: kept, but in no total


def recategorize(conn: Connection, cats: Categories) -> Recategorized:
    """Run the rules over every row. A manual category is never replaced."""
    txns = list_transactions(conn)
    legs = confirmed_leg_ids(conn)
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
        if (n.channel, key, source) != (t.channel, t.category_key, t.category_source):
            updates.append(CategoryUpdate(t.id, n.channel, key, source))
    set_categories(conn, updates)
    return Recategorized(len(txns), len(updates), manual, unknown_key)


def mark_confirmed_transfer(conn: Connection, txn_ids: Sequence[int], cats: Categories) -> None:
    """Rows that have just become legs of a confirmed transfer: Self transfer, unless a category was chosen by hand
    or a rule that knows more than "Fund transfers" gave one."""
    updates = [CategoryUpdate(t.id, t.channel, own, "rule") for t in get_transactions(conn, txn_ids).values()
               if t.category_source != "manual"
               and (own := categorize.confirmed_transfer_category(t.category_key, cats)) != t.category_key]
    set_categories(conn, updates)


def release_confirmed_transfer(conn: Connection, txn_ids: Sequence[int], cats: Categories) -> None:
    """Rows that are no longer legs of a confirmed transfer: those the transfer made Self transfer go back to what
    the rules say. A Self transfer the user chose is theirs and stays."""
    updates: list[CategoryUpdate] = []
    for t in get_transactions(conn, txn_ids).values():
        if t.category_key == categorize.SELF_TRANSFER and t.category_source == "rule":
            n = parse(t.narration)
            updates.append(CategoryUpdate(t.id, n.channel, *categorize.categorize(n, t.direction, cats)))
    set_categories(conn, updates)


def release_unlinked_transfers(conn: Connection, cats: Categories) -> None:
    """Rows a confirmed transfer made Self transfer that are in no confirmed transfer any more, because an undo removed
    the link with the other row."""
    legs = confirmed_leg_ids(conn)
    release_confirmed_transfer(
        conn, [t.id for t in list_transactions(conn)
               if t.category_key == categorize.SELF_TRANSFER and t.category_source == "rule" and t.id not in legs], cats)


def reload_categories(conn: Connection, path: Path | None = None) -> tuple[Categories, Recategorized]:
    """Read categories.yaml again and re-run the rules. A bad file raises CategoryFileError and the
    categories in force stay as they were."""
    cats = categorize.load_categories(path)
    result = recategorize(conn, cats)
    categorize.set_active(cats)
    return cats, result
