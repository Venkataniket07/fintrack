"""Applying categories to stored rows: re-running the rules and reloading categories.yaml."""

from dataclasses import dataclass
from pathlib import Path

from app import categorize
from app.categorize import Categories
from app.narration import parse
from app.repo.db import Connection
from app.repo.transactions import CategoryUpdate, list_transactions, set_categories


@dataclass(frozen=True)
class Recategorized:
    rows: int  # rows looked at
    changed: int  # rows whose channel or category changed
    manual: int  # rows categorised by hand, whose category was kept


def recategorize(conn: Connection, cats: Categories) -> Recategorized:
    """Run the rules over every row. A manual category is never replaced."""
    txns = list_transactions(conn)
    updates: list[CategoryUpdate] = []
    manual = 0
    for t in txns:
        n = parse(t.narration)
        if t.category_source == "manual":
            manual += 1
            if n.channel != t.channel:  # set_categories keeps the manual category, only the channel changes
                updates.append(CategoryUpdate(t.id, n.channel, None, "none"))
            continue
        key, source = categorize.categorize(n, t.direction, cats)
        if (n.channel, key, source) != (t.channel, t.category_key, t.category_source):
            updates.append(CategoryUpdate(t.id, n.channel, key, source))
    set_categories(conn, updates)
    return Recategorized(len(txns), len(updates), manual)


def reload_categories(conn: Connection, path: Path | None = None) -> tuple[Categories, Recategorized]:
    """Read categories.yaml again and re-run the rules. A bad file raises CategoryFileError and the
    categories in force stay as they were."""
    cats = categorize.load_categories(path)
    result = recategorize(conn, cats)
    categorize.set_active(cats)
    return cats, result
