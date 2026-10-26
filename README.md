# FinTrack

Local-only personal finance app for Indian bank statements. No network calls, no telemetry; the API binds to 127.0.0.1 only. Build plan and findings: [plan.md](plan.md). Parser rules per bank: [docs/format-notes.md](docs/format-notes.md).

Status: v2 is being built phase by phase (phase 0 = skeleton).

## Layout
| Path | What |
|---|---|
| `backend/` | FastAPI app (`app/`), parsers, categorizer, pytest tests and fixtures |
| `backend/banks/` | One YAML profile per bank (HDFC, Indian Bank, SBI) read by the spreadsheet importer in `app/sheets.py`. Adding a bank means adding a file |
| `frontend/` | Angular app (standalone components, signals, Angular Material) |
| `test-data/` | Your real statements (git-ignored, never committed) |
| `review/` | Generated review reports (git-ignored) |

## Setup
Needs Python 3.12+ and Node 20.19+ (24 works). On Windows without `make`, use `.\tasks.ps1 <target>`; the targets are the same. `tasks.ps1` finds a Node 20+ on your PATH (for example the nvm one) and uses it for its own run only, then restores PATH, so a system Node 16 for other projects is never changed. Running `ng` or `npm` by hand inside `frontend/` still uses whichever Node your shell has.
```
make setup          # .\tasks.ps1 setup   (venv, backend deps, npm install)
make run            # .\tasks.ps1 run   Daily use: builds the UI and serves it with the API on http://127.0.0.1:8000 (one port, no dev servers)
make dev-api        # API on http://127.0.0.1:8000  (GET /api/health)
make dev-ui         # Angular dev server on http://localhost:4300 (port set in frontend/angular.json), proxies /api to the API
make test           # backend and frontend tests
```
**Daily use:** `.\tasks.ps1 run`, then open http://127.0.0.1:8000. It rebuilds the UI each time (about a minute) and stops with Ctrl+C. It refuses to start if port 8000 is already in use; `dev-api` and `dev-ui` are for development only. `FINTRACK_PORT` changes the port.

## Checking the parser against a real statement
```
cd backend
..\.venv\Scripts\python -m app.tools.review "..\test-data\HDFC.pdf" [--password PW] [--export-golden]
```
It takes spreadsheets (`.xlsx`, `.xls`, `.csv`) the same way as PDFs; for a spreadsheet the report also compares the footer totals the bank prints with the parsed rows. Open `review/HDFC.html` beside the PDF. It shows totals, checks (balance breaks, debit and credit both set, header text in narrations, row count against the PDF's date lines), every parsed row, and the raw page text. `--export-golden` writes a draft to `test-data/golden/`; after you correct it, `make test-real` holds the parser to it.

## Tests
- Run only what you changed: `make test-impact F=app/sheets.py` (tests that import those files), `make test-backend A=core` (one area folder: `core`, `importers`, `tools`, `api`), `make test-frontend N=dashboard`. On Windows: `.\tasks.ps1 test-impact app/sheets.py`, `.\tasks.ps1 test-backend core`, `.\tasks.ps1 test-frontend dashboard`.
- `make test-backend`: synthetic fixtures (HDFC and Indian Bank layouts, generated in `backend/tests/fixtures`; expected rows in its README). Tests marked `xfail(strict)` pin known parser bugs from plan.md.
- `make test-real`: only the golden files you made from real statements; skipped if there are none.
- `make fixtures`: writes the synthetic statements to `backend/tests/fixtures/out/` so you can open them.
