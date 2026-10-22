import os
from pathlib import Path

# Local-only app: never bind to anything but loopback.
HOST = "127.0.0.1"
PORT = int(os.environ.get("FINTRACK_PORT", "8000"))

# Fresh v2 database at the project root, beside the old ref_test.db (which is never opened).
DEFAULT_DB = Path(__file__).resolve().parents[2] / "fintrack_v2.db"
DB_URL = os.environ.get("FINTRACK_DB_URL", f"sqlite:///{DEFAULT_DB.as_posix()}")

# Host header check: a site whose name resolves to 127.0.0.1 (DNS rebinding) is refused.
ALLOWED_HOSTS = ("127.0.0.1", "localhost")

# Login limits (plan/limits-and-risks.md). The cookie is HttpOnly, SameSite=Strict, Path=/api.
SESSION_COOKIE = "fintrack_session"
SESSION_IDLE_SECONDS = 30 * 60
SESSION_MAX_SECONDS = 12 * 60 * 60
LOGIN_FAILURES_BEFORE_WAIT = 5
LOGIN_WAIT_FIRST_SECONDS = 30  # doubles with each further failure
LOGIN_WAIT_MAX_SECONDS = 15 * 60
