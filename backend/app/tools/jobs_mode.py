"""Show or set who does a piece of background work. Nothing is printed but the modes.

    python -m app.tools.jobs_mode [after_import|rules_apply] [MODE] [--db PATH]

after_import (thread or jobs): the steps after an import. rules_apply (request or jobs): applying, resuming and undoing a
ruleset's move of the stored rows. `jobs` is the job queue, which keeps the work through a stop or a crash and records
every attempt. Going back is always possible: a job already queued still runs. With no name every flag is shown; with a
name and no mode, that one. FINTRACK_JOBS_AFTER_IMPORT and FINTRACK_JOBS_RULES_APPLY, when set, win over the saved
choice. Defaults to the app's database (FINTRACK_DB_URL); a missing database is reported, not created.
"""
import argparse
from collections.abc import Sequence
from pathlib import Path

from .. import config
from ..repo.db import connect, db_path
from ..services import jobs_mode

LABEL = {"jobs_after_import": "Steps after an import run in", "jobs_rules_apply": "A rules apply, resume or undo runs in"}
NAMES = {"after_import": jobs_mode.AFTER_IMPORT, "rules_apply": jobs_mode.RULES_APPLY}


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("name", nargs="?", choices=NAMES, help="which flag; none shows all")
    ap.add_argument("mode", nargs="?", help="the mode to save; none shows the current one")
    ap.add_argument("--db", help="database file; default is the app's own")
    a = ap.parse_args(argv)
    if a.mode and not a.name:
        ap.error("name the flag before the mode")
    path = Path(db_path(a.db or config.DB_URL))
    if not path.is_file():
        print(f"No database at {path}. Nothing was changed.")
        return 1
    flags = [NAMES[a.name]] if a.name else list(jobs_mode.FLAGS)
    conn = connect(str(path))
    try:
        if a.mode:
            try:
                jobs_mode.set_mode(conn, a.mode, flags[0])
            except ValueError as e:
                print(f"{e}. Nothing was changed.")
                return 1
        lines = [f"{LABEL[f.key]}: {jobs_mode.mode(conn, f)}." for f in flags]
        decided = [f for f in flags if f.env is not None]
    finally:
        conn.close()
    print("\n".join(lines))
    for f in decided:
        print(f"FINTRACK_{f.key.upper()} is set and decides; the saved choice applies when it is not.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
