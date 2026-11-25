import os
from pathlib import Path

# Local-only app: never bind to anything but loopback.
HOST = "127.0.0.1"
PORT = int(os.environ.get("FINTRACK_PORT", "8000"))

# The database, at the project root.
DEFAULT_DB = Path(__file__).resolve().parents[2] / "fintrack_v2.db"
DB_URL = os.environ.get("FINTRACK_DB_URL", f"sqlite:///{DEFAULT_DB.as_posix()}")

# Host header check: a site whose name resolves to 127.0.0.1 (DNS rebinding) is refused.
ALLOWED_HOSTS = ("127.0.0.1", "localhost")

# The built Angular app (`tasks.ps1 run`), served by the API on the same port. Read at call time.
UI_DIR = Path(os.environ.get("FINTRACK_UI_DIR", Path(__file__).resolve().parents[2] / "frontend" / "dist" / "frontend" / "browser"))

# FINTRACK_DEBUG=1 serves the OpenAPI schema and Swagger page at /api/docs. Off otherwise: it lists every route.
DEBUG = os.environ.get("FINTRACK_DEBUG") == "1"

# Login limits. The cookie is HttpOnly, SameSite=Strict, Path=/api. The two session times are the defaults: the
# Settings page saves its own in the database, and those win.
SESSION_COOKIE = "fintrack_session"
# FINTRACK_COOKIE_SECURE=1 when the app is served over https (uvicorn --ssl-certfile/--ssl-keyfile): the cookie
# becomes Secure, takes the __Host- prefix and Path=/, which a browser holds to those rules. Read at call time.
COOKIE_SECURE = os.environ.get("FINTRACK_COOKIE_SECURE") == "1"
# First setup needs the code FinTrack prints at start (services/auth.py). Not an environment setting; tests turn it off.
SETUP_CODE_REQUIRED = True
SESSION_IDLE_SECONDS = 10 * 60
SESSION_MAX_SECONDS = 12 * 60 * 60
LOGIN_FAILURES_BEFORE_WAIT = 5
LOGIN_WAIT_FIRST_SECONDS = 30  # doubles with each further failure
LOGIN_WAIT_MAX_SECONDS = 15 * 60

# The one network call: a new password is also looked up on Have I Been Pwned by the first 5 characters of its SHA-1
# (app/breach_online.py). "auto" tries it and falls back to the local list when it cannot; "off" never goes online.
# Read at call time.
BREACH_CHECK = os.environ.get("FINTRACK_BREACH_CHECK", "auto").strip().lower()
if BREACH_CHECK not in ("auto", "off"):
    raise ValueError("FINTRACK_BREACH_CHECK must be auto or off")

# Rows a rules apply, undo or preview reads and writes in one transaction (the write lock is held that long). 1,000 had the
# best median and the shortest total in the measurement; the saved setting `rules_apply_chunk` wins over it.
RULES_APPLY_CHUNK = 1000

# The background job workers (services/jobs.py): how many threads, how long a worker holds a job before its lease must be
# renewed (a chunk of work between two renewals must be shorter), and how often an idle worker looks for work.
# Who runs the steps after an import: "thread" (the thread in services/after_import.py) or "jobs" (the job queue). When set
# it wins over the choice saved in the database.
JOBS_AFTER_IMPORT = os.environ.get("FINTRACK_JOBS_AFTER_IMPORT", "").strip().lower() or None
if JOBS_AFTER_IMPORT not in (None, "thread", "jobs"):
    raise ValueError("FINTRACK_JOBS_AFTER_IMPORT must be thread or jobs")
# Who applies, resumes and undoes a ruleset's move of the stored rows: "request" (in the request) or "jobs" (a job in the
# queue; the Rules page shows progress). When set it wins over the choice saved in the database.
JOBS_RULES_APPLY = os.environ.get("FINTRACK_JOBS_RULES_APPLY", "").strip().lower() or None
if JOBS_RULES_APPLY not in (None, "request", "jobs"):
    raise ValueError("FINTRACK_JOBS_RULES_APPLY must be request or jobs")
JOB_WORKERS = 1
JOB_LEASE_SECONDS = 60.0
JOB_POLL_SECONDS = 1.0
JOB_REAP_SECONDS = 30.0
JOB_HISTORY_DAYS = 30  # finished jobs older than this are deleted by the daily prune
JOB_SCHEDULE_SECONDS = 30.0
JOB_SCHEDULE_GRACE_SECONDS = 120.0  # a skipped schedule still runs a slot no older than this

# How long a connection waits for another's write lock before "database is locked". Read at call time.
DB_BUSY_SECONDS = 10.0

# Original statement files, one per sha256 (app/storage.py). Real statements: git-ignored, never in tests.
UPLOADS_DIR = Path(os.environ.get("FINTRACK_UPLOADS_DIR", Path(__file__).resolve().parents[2] / "uploads"))
MAX_STORED_UPLOAD_BYTES = int(os.environ.get("FINTRACK_UPLOAD_QUOTA_BYTES", str(1024 * 1024 * 1024)))
if MAX_STORED_UPLOAD_BYTES < 0:
    raise ValueError("FINTRACK_UPLOAD_QUOTA_BYTES must be non-negative")

# Where a download is built before it is sent (app/services/backup.py). Emptied at startup. Git-ignored.
STAGING_DIR = Path(os.environ.get("FINTRACK_STAGING_DIR", Path(__file__).resolve().parents[2] / "staging"))

# The rotating log file (app/logs.py). FINTRACK_LOG_LEVEL picks the level (default INFO). Git-ignored.
LOG_DIR = Path(os.environ.get("FINTRACK_LOG_DIR", Path(__file__).resolve().parents[2] / "logs"))

# Import limits. Read at call time, so tests can lower them.
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_BODY_BYTES = 1024 * 1024  # any other request body: the largest legitimate one is a few thousand ids
MAX_PDF_PAGES = 500
MAX_IMPORT_ROWS = 50_000
FIRST_ROW_DATE = "1990-01-01"  # a row dated before this, or more than a year ahead, is a misread, not a transaction
MAX_GRID_ROWS = 100_000  # rows a sheet or CSV may have, blank ones included, before it is read at all
MAX_GRID_COLUMNS = 1_000
MAX_GRID_CELLS = 5_000_000  # rows x columns: a lone cell far down a sheet makes every cell before it
MAX_INFLATED_BYTES = 64 * 1024 * 1024  # an xlsx's parts together, once unzipped (a 50,000-row sheet is about 19 MB)
MAX_STREAM_BYTES = 32 * 1024 * 1024  # one flate stream of a PDF, once inflated
# A statement is read in a child process the server can stop (app/isolated.py). FINTRACK_PARSE_ISOLATED=0 reads in
# the server's own process, for a machine that cannot confine the child.
PARSE_ISOLATED = os.environ.get("FINTRACK_PARSE_ISOLATED", "1") != "0"
PARSE_TIMEOUT_SECONDS = 120  # one read; a background read gets PARSE_JOB_TIMEOUT_SECONDS but must report a page every PARSE_IDLE_SECONDS
PARSE_JOB_TIMEOUT_SECONDS = 900
PARSE_IDLE_SECONDS = 60
PARSE_MEMORY_BYTES = 2 * 1024 * 1024 * 1024  # a 50,000-row xlsx peaks near 0.5 GB
PARSE_MAX_CONCURRENT = 3  # children alive at once; PREVIEW_MAX_JOBS of them may be background reads
PREVIEW_MAX_HELD = 20
PREVIEW_MAX_HELD_BYTES = 100 * 1024 * 1024  # held previews together: each one's original file plus PREVIEW_ROW_BYTES per parsed row
PREVIEW_ROW_BYTES = 600  # what a parsed row takes in memory (measured about 530 with a 108-character narration)
PREVIEW_TTL_SECONDS = 15 * 60
BACKGROUND_PDF_PAGES = 50  # a PDF with more pages can be read in the background (services/preview_jobs.py)
PREVIEW_MAX_JOBS = 2  # background reads running at once; another is refused until one ends
