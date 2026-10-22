import os
from pathlib import Path

# Local-only app: never bind to anything but loopback.
HOST = "127.0.0.1"
PORT = int(os.environ.get("FINTRACK_PORT", "8000"))

# Fresh v2 database at the project root, beside the old ref_test.db (which is never opened).
DEFAULT_DB = Path(__file__).resolve().parents[2] / "fintrack_v2.db"
DB_URL = os.environ.get("FINTRACK_DB_URL", f"sqlite:///{DEFAULT_DB.as_posix()}")
