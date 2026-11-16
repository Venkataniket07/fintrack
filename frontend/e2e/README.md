# Browser smoke test

From `frontend/`, run `npm run build` then `npm run test:e2e` using Node 24,
the installed backend requirements and Chrome, Chromium or Edge. No extra npm or Python dependency.
CI runs this against the production build on Ubuntu; local Windows runs use the repo virtualenv.

The runner starts its own loopback server on an OS-assigned port, with a new temporary
database, uploads, staging, logs and browser profile. It never connects to an existing
FinTrack instance. Only password setup is seeded through the test API; the browser must
log in, upload an invented two-row CSV, confirm the new-account import, and confirm undo.
Checks cover the login redirect, exact saved dates/amounts/directions, active/undone history,
retention of the original file, removal of transactions, reload persistence and browser errors.
Browser interactions use Chrome DevTools Protocol with Node's built-in WebSocket.

Optional environment overrides:

- `FINTRACK_E2E_PYTHON`: Python executable (defaults to the repo `.venv`).
- `FINTRACK_E2E_BROWSER`: browser executable (otherwise probes standard install paths).
- `FINTRACK_E2E_UI`: built `browser/` directory (relative paths resolve from the working directory).

Each UI wait is bounded to 30 seconds, CDP calls to 10 seconds, the whole run to 180 seconds.
Processes are stopped after the test. Successful runs remove their scratch directory;
failures print its path and retain a screenshot, page text, process log and synthetic state.
CI uploads the screenshot/text/log. This is one desktop happy-path smoke test, not a
cross-browser, accessibility or exhaustive workflow suite. Setup-code validation and
encrypted/malformed inputs remain in the backend and component tests.
