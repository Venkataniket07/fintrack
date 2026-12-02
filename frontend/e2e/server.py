"""Serve a fresh, synthetic-only database for the browser tests.

FINTRACK_E2E_FROZEN_CLOCK=1 freezes the server clock (frozen_clock.py); the Playwright specs set it.
"""
import os
from pathlib import Path
import socket
import sys


def main() -> None:
    work, ui = (Path(value).resolve() for value in sys.argv[1:])
    for key, value in {
        "DB_URL": "sqlite:///" + (work / "scratch.db").as_posix(),
        "UPLOADS_DIR": str(work / "uploads"),
        "STAGING_DIR": str(work / "staging"),
        "LOG_DIR": str(work / "logs"),
        "UI_DIR": str(ui),
        "COOKIE_SECURE": "0",
        "PARSE_ISOLATED": "1",
        "UPLOAD_QUOTA_BYTES": str(1024 * 1024),
    }.items():
        os.environ["FINTRACK_" + key] = value
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
    from app import config
    config.SETUP_CODE_REQUIRED = False
    from app.main import app
    from fastapi.testclient import TestClient

    if os.environ.get("FINTRACK_E2E_FROZEN_CLOCK") == "1":
        import frozen_clock

        frozen_clock.install()
    import uvicorn

    with TestClient(app, base_url="http://127.0.0.1") as client:
        # The Setup screen is only reachable while no password exists.
        if os.environ.get("FINTRACK_E2E_NO_PASSWORD") != "1":
            response = client.post("/api/auth/setup", json={"password": "browser-test-password"})
            assert response.status_code == 200, response.text
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        print(f"URL=http://127.0.0.1:{port}", flush=True)
        uvicorn.Server(uvicorn.Config(app, access_log=False)).run(sockets=[sock])


if __name__ == "__main__":
    main()
