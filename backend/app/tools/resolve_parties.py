"""Give every row imported before counterparty resolution (task 10.1) its party. Counts only are printed.

    python -m app.tools.resolve_parties [--db PATH] [--dry-run]

Rows whose party nobody has set get the party their narration names; parties and aliases are made as needed.
A party the user chose, even "nobody", is never replaced, and a second run changes nothing. With --dry-run
everything is rolled back, so the counts show what a real run would do. Defaults to the app's database
(FINTRACK_DB_URL); a missing database is reported, not created. New imports do this themselves.
"""
import argparse
from collections.abc import Sequence
from pathlib import Path

from .. import config
from ..repo.db import connect, db_path
from ..services import counterparties


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--db", help="database file; default is the app's own")
    ap.add_argument("--dry-run", action="store_true", help="count what would change and write nothing")
    a = ap.parse_args(argv)
    path = Path(db_path(a.db or config.DB_URL))
    if not path.is_file():
        print(f"No database at {path}. Nothing was changed.")
        return 1
    conn = connect(str(path))
    try:
        if a.dry_run:
            conn.execute("BEGIN")  # the pass joins it as a savepoint, and all of it is undone below
        try:
            done = counterparties.backfill(conn)
        finally:
            if a.dry_run:
                conn.execute("ROLLBACK")
    finally:
        conn.close()
    verb = "would be given a party" if a.dry_run else "given a party"
    print(f"{done.rows} rows {verb}; {done.created} parties {'would be ' if a.dry_run else ''}made.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
