"""Show or set who runs the steps after an import. Nothing is printed but the mode.

    python -m app.tools.jobs_mode [thread|jobs] [--db PATH]

thread: one background thread in the app, as before. jobs: the job queue, which keeps the work through a stop or a crash,
retries a step that failed and records every attempt. Going back is always possible: a job already queued still runs.
FINTRACK_JOBS_AFTER_IMPORT, when set, wins over the saved choice. Defaults to the app's database (FINTRACK_DB_URL); a
missing database is reported, not created.
"""
import argparse
from collections.abc import Sequence
from pathlib import Path

from .. import config
from ..repo.db import connect, db_path
from ..services import jobs_mode


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("mode", nargs="?", choices=jobs_mode.MODES, help="the mode to save; none shows the current one")
    ap.add_argument("--db", help="database file; default is the app's own")
    a = ap.parse_args(argv)
    path = Path(db_path(a.db or config.DB_URL))
    if not path.is_file():
        print(f"No database at {path}. Nothing was changed.")
        return 1
    conn = connect(str(path))
    try:
        if a.mode:
            jobs_mode.set_mode(conn, a.mode)
        now = jobs_mode.mode(conn)
    finally:
        conn.close()
    print(f"Steps after an import run in: {now}.")
    if config.JOBS_AFTER_IMPORT is not None:
        print("FINTRACK_JOBS_AFTER_IMPORT is set and decides; the saved choice applies when it is not.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
