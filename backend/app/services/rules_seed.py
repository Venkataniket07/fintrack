"""categories.yaml as a stored ruleset: what gives a database its first rules, and the explicit, repeatable import of an edited file."""

import hashlib
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from app import categorize
from app.categorize import CategoryFileError, parse_categories
from app.repo import rules as repo
from app.repo.db import Connection, transaction
from app.rules.dsl import MAX_ITEMS
from app.rules.legacy import ruleset_from_categories


class RulesSeedError(Exception):
    """The file cannot become a ruleset. `code`: bad_file (the message names the file and line) or not_translatable."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Seeded:
    status: str  # created or activated (now the active ruleset) | drafted (kept apart from the active one) | unchanged
    ruleset_id: int
    version: int
    categories: int
    rules: int
    unknown_key_rows: int  # stored rows whose category is not in these rules


def _read(path: Path) -> tuple[bytes, str]:
    try:
        raw = path.read_bytes()
        return raw, raw.decode("utf-8")
    except FileNotFoundError:
        raise RulesSeedError("bad_file", f"{path.name} has a problem: file not found") from None
    except UnicodeDecodeError:
        raise RulesSeedError("bad_file", f"{path.name} has a problem: cannot be read: it is not UTF-8 text") from None
    except OSError as e:
        raise RulesSeedError("bad_file", f"{path.name} has a problem: cannot be read ({type(e).__name__})") from None


def import_categories(conn: Connection, path: Path | None = None, *, activate: bool = False) -> Seeded:
    """Store the file as a ruleset, in one transaction, and change nothing else: stored rows keep their categories.

    The first import (or one when nothing is active) makes the ruleset the active one. When another is active, a file
    with different rules becomes a draft that names the active one as its parent, so what runs does not change under the
    caller, unless `activate` asks for the draft to replace it. A file whose rules a stored ruleset already has is not
    stored again, whatever its formatting (a draft of it is activated if `activate` asks). An unreadable or invalid file
    is refused whole."""
    path = path or categorize.CATEGORIES_FILE
    raw, text = _read(path)
    try:
        cats = parse_categories(text, path.name)
    except CategoryFileError as e:
        where = f" on line {e.line}" if e.line else ""
        raise RulesSeedError("bad_file", f"{e.source} has a problem{where}: {e.detail}") from None
    if big := next((c for c in cats.items if len(c.keywords) > MAX_ITEMS), None):
        raise RulesSeedError("not_translatable", f"{path.name} is valid, but category '{big.key}' has {len(big.keywords)} "
                                                 f"keywords and a rule holds at most {MAX_ITEMS}")
    try:
        rs = ruleset_from_categories(cats)
    except ValidationError as e:
        raise RulesSeedError("not_translatable", f"{path.name} is valid but its rules do not fit the rules language: "
                                                 f"{e.errors()[0]['msg']}") from None
    with transaction(conn):
        same = repo.find_by_checksum(conn, rs.checksum())
        if same is not None and not (activate and same.state == "draft"):
            return Seeded("unchanged", same.id, same.version, len(rs.categories), len(rs.rules),
                          repo.rows_outside_categories(conn, same.id))
        active = repo.active_info(conn)
        info = same or repo.create_draft(conn, rs, source="seed", parent_version=active.version if active else None,
                                         source_sha256=hashlib.sha256(raw).hexdigest(), note="from categories.yaml")
        if active is None or activate:
            info = repo.activate(conn, info.id)
        status = "created" if active is None else "activated" if activate else "drafted"
        return Seeded(status, info.id, info.version, len(rs.categories), len(rs.rules),
                      repo.rows_outside_categories(conn, info.id))


def ensure_seeded(conn: Connection) -> None:
    """Give a database with no active ruleset the shipped default, so something always categorises: a new database, one
    restored from a backup that had none, one just erased. Nothing else changes. A file that cannot be used raises
    RulesSeedError and the database is left as it was."""
    with transaction(conn):
        if repo.active_info(conn) is None:
            import_categories(conn, activate=True)
