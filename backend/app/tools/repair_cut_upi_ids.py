"""Split payees that the old parser joined through a cut UPI ID (`2@axl` from `9000000001-2@axl`). Counts only.

    python -m app.tools.repair_cut_upi_ids [--db PATH] [--dry-run]

Rows the resolver gave such a payee are resolved afresh by the whole UPI ID, and the cut ID is removed from the
payee. A payee or row the user set is never changed, and a second run changes nothing. With --dry-run everything
is rolled back, so the counts show what a real run would do. Back the database up first. Defaults to the app's
database (FINTRACK_DB_URL); a missing database is reported, not created.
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
            done = counterparties.repair_cut_vpas(conn)
        finally:
            if a.dry_run:
                conn.execute("ROLLBACK")
    finally:
        conn.close()
    w = "would be " if a.dry_run else ""
    print(f"{done.rows} rows {w}moved off a cut UPI ID; {done.created} payees {w}made; "
          f"{done.aliases} aliases {w}removed.")
    if done.kept:
        print(f"{done.kept} added by hand were left; review them in People.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
