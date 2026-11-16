"""Erase all data: the database's rows, every stored statement, the before-migration copies and what a download left in
staging. The app is then as it was on a first run, and asks for a new setup code. Needs the password again, and a wrong
one counts toward the login wait. Copies the user made (backups, exports) are theirs and are not touched."""

import logging
from dataclasses import dataclass

from app import storage
from app.repo import db as db_repo
from app.repo import erase as repo
from app.repo.db import Connection
from app.services import auth, backup, preview, preview_jobs

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Erased:
    statement_files: int
    migration_copies: int


@storage.access()
def erase_all(conn: Connection, password: str) -> Erased:
    auth.check_password(conn, password)
    repo.erase_all_rows(conn)  # first: this is the part that matters if the process stops half-way
    files = storage.delete_all()
    copies = db_repo.remove_migration_copies()
    backup.sweep_staging()
    preview.forget_all()
    preview_jobs.forget_all()
    log.warning("all data erased: %d statement files, %d migration copies", files, copies)
    auth.announce_setup(auth.open_setup(conn))
    return Erased(files, copies)
