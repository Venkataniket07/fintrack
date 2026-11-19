# backend/tests

pytest suites for the backend, in one folder per area. Every test uses invented data: no real statement, name,
account number or amount is committed (the tests in `real/` read files that stay on your machine).

## Structure
| Folder | What it covers |
|---|---|
| `core/` | Pure rules in `app/`: money, narration, categories, chain and checks, transfer matching, recurring, coverage, storage |
| `importers/` | Reading statements: bank profiles, spreadsheets, PDFs by column position, headers, edge layouts |
| `fuzz/` | Deterministic mutations across CSV/XLS/XLSX/PDF, confined by size/time/memory budgets; [commands and replay](fuzz/README.md) |
| `repo/` | `app/repo/` and the schema: constraints, migrations, queries |
| `api/` | The routers and the services behind them, through `TestClient` and direct calls |
| `tools/` | The command-line tools in `app/tools/` |
| `real/` | Golden-file checks on real statements in `../test-data/` (git-ignored); skipped by default |
| `fixtures/` | Synthetic statement files built by `make.py` from `statements.py`; see [fixtures/README.md](fixtures/README.md) (generated, with `fixtures/out/`) |
| `conftest.py` | `fx` (the synthetic files, written once per run), the expected rows per bank, and the autouse fixtures that keep every test off the real database, originals, logs and staging folder |
| `test_isolation.py` | Fails if a test can still see the real data paths |
| `impact.py` | Picks the test files that import a changed file |

## Running
- Everything except `real/`: `.\tasks.ps1 test-backend` (`pytest.ini` adds `-m "not real"`).
- One area: `.\tasks.ps1 test-backend core` (also `importers`, `repo`, `api`, `tools`).
- Parser fuzz corpus: `.\tasks.ps1 test-backend fuzz`; also included in the default backend suite and CI.
- Only what a change can affect: `.\tasks.ps1 test-impact app/sheets.py`.
- Real statements: `.\tasks.ps1 test-real`. They need the files and golden JSON under `test-data/`.

## Conventions
- Invented names, numbers and dates only. Narrations and layouts copy how banks write them; the values are made up.
- A test file opens with a docstring saying what it covers. In a long file, a plain comment above a group of
  tests states the rule that group pins; it is not a section banner.
- Change a fixture in `statements.py`; `python -m tests.fixtures.make` (from `backend/`) rewrites `fixtures/out/` and `fixtures/README.md`. Do not edit those by hand.

## Gotchas
- Every test starts with `config.DB_URL`, `UPLOADS_DIR`, `LOG_DIR` and `STAGING_DIR` inside its own `tmp_path`. A test that needs a specific path patches it again; a test of the default location asserts `config.DEFAULT_DB`, which is a constant and unaffected.
- `conftest.py` counts as imported by every test, so `impact.py` picks the whole suite when it changes.
- `tests/real/` is never picked by `impact.py`.
- The `api/` files named `*_service.py` call the services directly, not through HTTP.
