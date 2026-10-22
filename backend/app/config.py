import os

# Local-only app: never bind to anything but loopback.
HOST = "127.0.0.1"
PORT = int(os.environ.get("FINTRACK_PORT", "8000"))
