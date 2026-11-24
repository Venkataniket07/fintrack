"""Write the active ruleset to a JSON file, the way to keep a copy of your rules outside the database.

    python -m app.tools.rules_export --out FILE [--db PATH] [--version N]

The file holds the categories and the rules (their tests, priorities and categories) and the version's number and checksum,
nothing from any transaction. A file that exists is not overwritten. `--version` exports another stored version instead of
the active one. Defaults to the app's database (FINTRACK_DB_URL); a missing database is reported, not created.
"""
import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from .. import config
from ..repo import rules as repo
from ..repo.db import connect, db_path


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--out", required=True, help="the file to write; it must not exist")
    ap.add_argument("--db", help="database file; default is the app's own")
    ap.add_argument("--version", type=int, help="a stored version; default is the active one")
    a = ap.parse_args(argv)
    path = Path(db_path(a.db or config.DB_URL))
    if not path.is_file():
        print(f"No database at {path}. Nothing was written.")
        return 1
    out = Path(a.out)
    if out.exists():
        print(f"{out} exists. Nothing was written.")
        return 1
    conn = connect(str(path))
    try:
        info = (next((i for i in repo.list_infos(conn) if i.version == a.version), None) if a.version is not None
                else repo.active_info(conn))
        if info is None:
            print(f"No ruleset version {a.version}." if a.version is not None else "No ruleset is active. Nothing was written.")
            return 1
        rs = repo.load(conn, info.id)
    finally:
        conn.close()
    body = {"version": info.version, "state": info.state, "checksum": info.checksum, **rs.model_dump(mode="json")}
    out.write_text(json.dumps(body, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote ruleset v{info.version} ({len(rs.categories)} categories, {len(rs.rules)} rules) to {out}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
