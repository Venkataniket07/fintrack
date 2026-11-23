"""The one place a database connection is opened."""

import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from glob import escape as glob_escape
from pathlib import Path

from app import config
from app.repo import backup

SCHEMA = Path(__file__).resolve().parents[2] / "schema.sql"
MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"
SCHEMA_VERSION = 1  # the PRAGMA user_version that schema.sql sets; migrations take it higher
_MIGRATION_NAME = re.compile(r"(\d{3})_[a-z0-9_]+\.sql")
_SQLITE = "sqlite:///"
BACKUPS_DIRNAME = "backups"  # beside the database file
KEEP_BACKUPS = 3

Connection = sqlite3.Connection  # for type hints above the repo layer, which never imports sqlite3


def db_path(url: str) -> str:
    """`sqlite:///<path>` or a bare file path -> the path sqlite3 opens."""
    if url.startswith(_SQLITE):
        url = url.removeprefix(_SQLITE)
    elif "://" in url:
        raise ValueError(f"unsupported database URL scheme: {url.partition('://')[0]}")
    if not url:
        raise ValueError("empty database path")  # sqlite3 would open a throwaway temp DB
    return url


def utc_now() -> str:
    """Timestamp for created_at columns: ISO 8601, UTC. The schema has no default."""
    return datetime.now(UTC).isoformat()


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[None]:
    """All or nothing. Repo functions that write several rows open their own; inside one of these they
    become a savepoint, so a service can make several of them one unit. The outermost one takes the write
    lock at once: a deferred BEGIN that reads first and writes later can find the database changed under it
    and fail with SQLITE_BUSY_SNAPSHOT without waiting at all."""
    nested = conn.in_transaction
    if nested:
        conn.execute("SAVEPOINT nested")
    else:
        conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        conn.execute("ROLLBACK TO nested" if nested else "ROLLBACK")
        if nested:
            conn.execute("RELEASE nested")
        raise
    try:
        conn.execute("RELEASE nested" if nested else "COMMIT")
    except BaseException:
        if not nested and conn.in_transaction:  # a deferred foreign key can refuse the commit and leave it open
            conn.execute("ROLLBACK")
        raise


def require_paise(value: object, what: str) -> int:
    """`value` as an int; a float, string or bool is a bug, not an amount (bool is an int subclass)."""
    if type(value) is not int:
        raise TypeError(f"{what} must be integer paise")
    return value


def clean_name(name: str) -> str:
    """Trim a display name; blank is refused (the schema only rejects the empty string)."""
    name = name.strip()
    if not name:
        raise ValueError("name must not be blank")
    return name


def migrations(folder: Path) -> list[tuple[int, Path]]:
    """The `NNN_name.sql` files in `folder`, numbered 002, 003, ... with no gap or repeat.

    A misnamed file would otherwise never run, so it is refused rather than skipped.
    """
    found: list[tuple[int, Path]] = []
    for path in sorted(folder.glob("*.sql")) if folder.is_dir() else []:
        m = _MIGRATION_NAME.fullmatch(path.name)
        if m is None:
            raise RuntimeError(f"migration {path.name} must be named NNN_name.sql (lowercase)")
        found.append((int(m.group(1)), path))
    if [n for n, _ in found] != list(range(SCHEMA_VERSION + 1, SCHEMA_VERSION + 1 + len(found))):
        raise RuntimeError(f"migration numbers must run {SCHEMA_VERSION + 1:03d}, {SCHEMA_VERSION + 2:03d}, ... "
                           "without a gap or repeat")
    return found


def latest_version() -> int:
    """The user_version a database has once connect() has applied every migration."""
    steps = migrations(MIGRATIONS)
    return steps[-1][0] if steps else SCHEMA_VERSION


def _migrate(conn: sqlite3.Connection, steps: list[tuple[int, Path]]) -> None:
    """Apply each step above the database's version: one transaction per file, which also sets the
    version, so a failure leaves that file entirely unapplied. Files hold no BEGIN or COMMIT. A step
    with a data move (repo/moves.py) runs it after the file, inside the same transaction."""
    from app.repo import moves  # moves reads the repo, which imports this module

    for number, path in steps:
        if number <= conn.execute("PRAGMA user_version").fetchone()[0]:
            continue
        try:
            conn.executescript("BEGIN;\n" + path.read_text(encoding="utf-8"))
            if (move := moves.AFTER.get(number)) is not None:
                move(conn)
            conn.execute(f"PRAGMA user_version = {number}")
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise


def remove_migration_copies(url: str | None = None) -> int:
    """Delete this database's before-migration copies in the backups folder beside it (they hold its data). Returns how many."""
    path = db_path(url or config.DB_URL)
    if path == ":memory:":
        return 0
    folder = Path(path).parent / BACKUPS_DIRNAME
    found = list(folder.glob(f"{glob_escape(Path(path).stem)}.before-v*.db")) if folder.is_dir() else []
    for p in found:
        p.unlink(missing_ok=True)
    return len(found)


def _back_up_before_migrating(conn: sqlite3.Connection, file: Path, version: int) -> None:
    """Copy the database to backups/<name>.before-v<next>.<date>_<time>.db beside it. A migration that
    cannot be preceded by a copy is not run: the copy is the only way back."""
    stamp = datetime.now(UTC).strftime("%Y-%m-%d_%H%M%S")
    dest = file.parent / BACKUPS_DIRNAME / f"{file.stem}.before-v{version + 1}.{stamp}.db"
    try:
        dest.parent.mkdir(exist_ok=True)
        backup.copy_database(conn, dest)
    except Exception as exc:
        if not isinstance(exc, FileExistsError):
            dest.unlink(missing_ok=True)  # a half-written copy would look like a good one
        raise RuntimeError(f"could not back up the database before migrating ({exc}); nothing was changed") from exc
    _prune_backups(dest.parent, file.stem)


def _prune_backups(folder: Path, stem: str) -> None:
    """Keep the newest KEEP_BACKUPS copies of this database; copies of other databases are left alone."""
    pattern = re.compile(re.escape(stem) + r"\.before-v(\d+)\.(\d{4}-\d\d-\d\d_\d{6})\.db")
    found = [(m.group(2), int(m.group(1)), f) for f in folder.iterdir() if (m := pattern.fullmatch(f.name))]
    for _, _, old in sorted(found)[:-KEEP_BACKUPS]:
        try:
            old.unlink()
        except OSError:
            pass  # an old copy that cannot be removed is not worth stopping the migration for


def open_read_only(path: str) -> sqlite3.Connection:
    """Open an existing database that cannot be written through this connection. It never migrates, so a
    database from an older app version is refused; open it in the app first."""
    conn = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True, isolation_level=None)
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        latest = latest_version()
        if version != latest:
            raise RuntimeError(f"database schema {version} is not this app's ({latest}); "
                               "open it in the app once so it is migrated, then try again")
        conn.execute("PRAGMA query_only = ON")
    except BaseException:
        conn.close()
        raise
    return conn


def connect(url: str | None = None, migrations_dir: Path | None = None) -> sqlite3.Connection:
    """Open the database, building it from schema.sql when it is new, then applying any newer
    migrations (backend/migrations/NNN_*.sql; `migrations_dir` is for tests).

    Autocommit (isolation_level=None): repo functions open their own BEGIN, so no write is left in
    an implicit transaction. A newer schema, or an unversioned database that already has tables
    is refused and left untouched.
    """
    steps = migrations(MIGRATIONS if migrations_dir is None else migrations_dir)  # before any file is touched
    latest = steps[-1][0] if steps else SCHEMA_VERSION
    # check_same_thread=False: FastAPI opens a request's connection, runs the route and closes it on
    # whichever worker threads are free. Each connection serves one request, one step at a time.
    path = db_path(url or config.DB_URL)
    conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False, timeout=config.DB_BUSY_SECONDS)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version > latest:
            raise RuntimeError(f"database schema {version} is newer than this app ({latest})")
        if version == 0 and conn.execute("SELECT count(*) FROM sqlite_master").fetchone()[0]:
            raise RuntimeError("not a FinTrack v2 database: it has tables but no schema version")
        conn.execute("PRAGMA journal_mode = WAL")
        if version == 0:
            conn.executescript(SCHEMA.read_text(encoding="utf-8"))  # one transaction, see schema.sql
        elif version < latest and path != ":memory:":
            _back_up_before_migrating(conn, Path(path), version)
        _migrate(conn, steps)
    except BaseException:
        conn.close()
        raise
    return conn
