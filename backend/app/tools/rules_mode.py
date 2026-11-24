"""Show or set which engine categorises. Nothing is printed but the mode.

    python -m app.tools.rules_mode [legacy|shadow|db] [--db PATH]

legacy: categories.yaml alone. shadow: the same, and when rows are categorised again (reloading categories) the stored
ruleset is run beside it and only the counts of rows where the two differ are logged; no category is taken from it.
db: the active stored ruleset decides, new rows, reports and filters included, and categories.yaml is not read; it needs a
ruleset (python -m app.tools.rules_import). Going back to legacy is always possible; copy the database first.
FINTRACK_RULES_ENGINE, when set, wins over the saved choice. Defaults to the app's database (FINTRACK_DB_URL); a missing
database is reported, not created.
"""
import argparse
from collections.abc import Sequence
from pathlib import Path

from .. import config
from ..repo.db import connect, db_path
from ..services import rules_mode


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("mode", nargs="?", choices=rules_mode.MODES, help="the mode to save; none shows the current one")
    ap.add_argument("--db", help="database file; default is the app's own")
    a = ap.parse_args(argv)
    path = Path(db_path(a.db or config.DB_URL))
    if not path.is_file():
        print(f"No database at {path}. Nothing was changed.")
        return 1
    conn = connect(str(path))
    try:
        if a.mode:
            try:
                rules_mode.set_mode(conn, a.mode)
            except ValueError as e:
                print(f"{e}. Nothing was changed.")
                return 1
        now = rules_mode.mode(conn)
    finally:
        conn.close()
    print(f"Rules engine: {now}.")
    if config.RULES_ENGINE is not None:
        print("FINTRACK_RULES_ENGINE is set and decides; the saved choice applies when it is not.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
