"""Fill an empty database from a JSON export (task 13.2). Counts only are printed.

    python -m app.tools.load_export EXPORT.json [--db PATH]

The export is the file from "Download JSON" (`GET /api/backup/export.json`). Rows keep their ids, so links,
series and imports still point at the right rows. It loads into an empty database only; with no --db that is
the app's own (FINTRACK_DB_URL), and a database that does not exist yet is created. All or nothing. The export
holds no password and no statement files: set the password when you first open the app, and copy `uploads/`
back from a backup zip if you want the original files.
"""
import argparse
from collections.abc import Sequence
from pathlib import Path

from .. import config
from ..repo.db import connect, db_path
from ..services import backup


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("export", help="the JSON export to load")
    ap.add_argument("--db", help="database file; default is the app's own")
    a = ap.parse_args(argv)
    src = Path(a.export)
    if not src.is_file():
        print(f"No export file at {src}. Nothing was changed.")
        return 1
    path = Path(db_path(a.db or config.DB_URL))
    existed = path.is_file()
    conn = connect(str(path))
    try:
        done = backup.load_json(conn, src)
    except backup.ExportError as e:
        conn.close()
        if not existed:  # the empty database made for this run, with its -wal and -shm
            for suffix in ("", "-wal", "-shm"):
                Path(f"{path}{suffix}").unlink(missing_ok=True)
        print(f"Not loaded: {e}. Nothing was changed.")
        return 1
    conn.close()
    print(f"Loaded {done.rows} rows into {path}: " + ", ".join(f"{t} {n}" for t, n in done.tables.items() if n) + ".")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
