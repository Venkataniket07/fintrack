"""Categorise every row again from categories.yaml, as POST /api/categories/reload does. Counts only are printed.

    python -m app.tools.reload_categories [--db PATH] [--file PATH]

A category you set by hand is never replaced. With the engine in shadow mode (python -m app.tools.rules_mode shadow) the
stored ruleset is also compared with the file's rules and one `rules shadow:` line says how many rows differ. A file with a
problem is refused with its line and nothing changes. With the engine set to db the file is not the rules, so this refuses.
Defaults to the app's database (FINTRACK_DB_URL); a missing database is reported, not created. The app reads
categories.yaml when it starts: restart it if you changed the file.
"""
import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from .. import config
from ..categorize import CategoryFileError
from ..repo.db import connect, db_path
from ..services import categories as category_service
from ..services.categories import CategoriesError


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--db", help="database file; default is the app's own")
    ap.add_argument("--file", help="categories file; default is backend/categories.yaml")
    a = ap.parse_args(argv)
    path = Path(db_path(a.db or config.DB_URL))
    if not path.is_file():
        print(f"No database at {path}. Nothing was changed.")
        return 1
    shadow_log = logging.getLogger("app.services.rules_shadow")  # its one line is counts and category keys only
    handler, was = logging.StreamHandler(sys.stdout), shadow_log.level
    handler.setFormatter(logging.Formatter("%(message)s"))
    shadow_log.addHandler(handler)
    shadow_log.setLevel(logging.INFO)
    conn = connect(str(path))
    try:
        cats, res = category_service.reload_categories(conn, Path(a.file) if a.file else None)
    except CategoriesError as e:
        print(f"{e} Nothing was changed.")
        return 1
    except CategoryFileError as e:
        where = f" on line {e.line}" if e.line else ""
        print(f"{e.source} has a problem{where}: {e.detail}. Nothing was changed.")
        return 1
    finally:
        conn.close()
        shadow_log.removeHandler(handler)
        shadow_log.setLevel(was)
    print(f"Reloaded {len(cats.items)} categories: {res.rows} rows looked at, {res.changed} changed, {res.manual} set by "
          f"hand kept ({res.unknown_key} of them in a category the file no longer has).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
