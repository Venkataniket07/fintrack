"""Set a new app password when the old one is forgotten. Run it on the machine that holds the database.

    python -m app.tools.reset_password [--db PATH]

Asks twice for the new password (nothing is echoed), ends every login session and clears any lockout.
Accounts, imports and transactions are left alone. The password is not accepted on the command line, so
it stays out of the shell history, and it is never printed or logged. Defaults to the app's database
(FINTRACK_DB_URL); a missing database is reported, not created.
"""
import argparse
from collections.abc import Sequence
from getpass import getpass
from pathlib import Path

from .. import config
from ..repo.db import connect, db_path
from ..services import auth


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--db", help="database file; default is the app's own")
    a = ap.parse_args(argv)
    path = Path(db_path(a.db or config.DB_URL))
    if not path.is_file():
        print(f"No database at {path}. Nothing was changed.")
        return 1
    new = getpass("New password: ")
    if new != getpass("New password again: "):
        print("The two entries differ. Nothing was changed.")
        return 1
    conn = connect(str(path))
    try:
        auth.reset_password(conn, new)
    except auth.AuthError as e:
        print(f"{e} Nothing was changed.")
        return 1
    finally:
        conn.close()
    print("Password changed. Every login session has ended; log in again with the new password.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
