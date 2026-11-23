"""Store categories.yaml in the database as a ruleset. Counts only are printed.

    python -m app.tools.rules_import [--db PATH] [--file PATH] [--activate] [--dry-run]

The first run makes the file's rules the active ruleset; a second run with the same rules changes nothing. If the
rules changed and another ruleset is active, the new one is stored as a draft and the active one stays, unless --activate
makes it the active one. No stored row's category is touched, and a file with a problem is refused with its line. With
--dry-run everything is rolled back. Defaults to the app's database (FINTRACK_DB_URL); a missing database is reported, not created.
"""
import argparse
from collections.abc import Sequence
from pathlib import Path

from .. import config
from ..repo.db import connect, db_path
from ..services import rules_seed

_SAID = {
    "created": "Ruleset v{v} stored and active: {c} categories, {r} rules.",
    "drafted": "Ruleset v{v} stored as a draft ({c} categories, {r} rules); the active ruleset is unchanged.",
    "activated": "Ruleset v{v} stored and now the active one: {c} categories, {r} rules.",
    "unchanged": "Ruleset v{v} already holds these rules. Nothing was changed.",
}


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--db", help="database file; default is the app's own")
    ap.add_argument("--file", help="categories file; default is backend/categories.yaml")
    ap.add_argument("--activate", action="store_true", help="make changed rules the active ruleset, not a draft")
    ap.add_argument("--dry-run", action="store_true", help="say what would be stored and write nothing")
    a = ap.parse_args(argv)
    path = Path(db_path(a.db or config.DB_URL))
    if not path.is_file():
        print(f"No database at {path}. Nothing was changed.")
        return 1
    conn = connect(str(path))
    try:
        if a.dry_run:
            conn.execute("BEGIN")  # the import joins it as a savepoint, and all of it is undone below
        try:
            done = rules_seed.import_categories(conn, Path(a.file) if a.file else None, activate=a.activate)
        except rules_seed.RulesSeedError as e:
            print(f"{e} Nothing was changed.")
            return 1
        finally:
            if a.dry_run:
                conn.execute("ROLLBACK")
    finally:
        conn.close()
    text = _SAID[done.status].format(v=done.version, c=done.categories, r=done.rules)
    if a.dry_run and done.status != "unchanged":
        text = "Dry run, nothing stored. Would store: " + text
    print(text)
    if done.unknown_key_rows:
        print(f"{done.unknown_key_rows} stored rows have a category these rules do not have; they keep it and sit in no total.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
