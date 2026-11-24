# FinTrack

A personal finance app for Indian bank statements. It runs on your own computer: no telemetry, and one network call only, the password check described under "First time" (switch it off with `FINTRACK_BREACH_CHECK=off`), no fonts or icons fetched from anywhere, and the API listens on 127.0.0.1 only. Your statements and your database stay in this folder.

You import statements (spreadsheet first, PDF as a second choice). FinTrack checks each one against its own running balance before anything is saved, then shows your transactions, who you paid, what is a transfer between your own accounts, what repeats every month, and where the money went.

Parser rules for each bank are one profile in [backend/banks](backend/banks/).

## Set up (once)
Needs Python 3.12+ and Node 22.22.3+, 24.15+ or 26+ (the range Angular 22.2 declares). Use PowerShell in this folder:
```
.\tasks.ps1 setup
```
It makes the `.venv`, installs the backend packages and runs `npm install` for the UI.

`backend/requirements-lock.txt` pins every package, including the ones the direct requirements pull in, at the versions the tests last passed with. To install exactly those: `.venv\Scripts\python -m pip install -r backend/requirements-lock.txt`. A GitHub Actions workflow (`.github/workflows/ci.yml`) runs both test suites on Windows and Linux from that file, and the browser smoke test on Linux; it has not run on a pushed commit yet. The app's version (`backend/app/version.py`) is shown in Settings, under About.

`tasks.ps1` finds a Node in that range on your PATH (for example one from nvm) and uses it for its own run only, then puts your PATH back. A system Node 16 kept for other projects is never changed. If you run `ng` or `npm` by hand in `frontend/`, they use whichever Node your shell has, so use `tasks.ps1` instead.

## Daily use
```
.\tasks.ps1 run
```
Then open http://127.0.0.1:8000. It builds the UI (about a minute), serves it together with the API on one port, and stops with Ctrl+C. It will not start if port 8000 is already in use. `FINTRACK_PORT` changes the port.

- **First time:** the window where you started the app prints a setup code (`First run. Open http://127.0.0.1:8000/ and enter this setup code…`). Enter it, then set a password (12 to 256 characters, and not a well-known or leaked one such as `password1234`). A new password is checked against a list of leaked passwords built into the app and, when the computer is online, against Have I Been Pwned: only the first 5 characters of the password's SHA-1 hash are sent, never the password, and the answer is matched here. If the computer is offline or the service does not answer, the built-in list alone decides and nothing breaks. The code is made at each start while no password is set and is shown nowhere else, so another user of the same computer who opens the page first cannot take the app over. There is no account name and no email.
- **Who is trusted:** FinTrack is for one person on their own computer. Anyone who can use the computer can reach the app's address, so the password (and disk encryption for the files) is what keeps others out. Wrong guesses from anyone share one count, so someone at the same machine can keep the owner waiting (up to 15 minutes at a time) by guessing; the reset tool below clears it.
- **Change the password:** open **Settings**, enter the current password and the new one twice. Every other login ends; this one stays. A wrong current password is refused and counts toward the same wait as a wrong login.
- **Every visit:** log in with that password. By default a login ends after 10 minutes without use, or after 12 hours; both can be changed in **Settings** (idle 2 to 60 minutes, absolute 1 to 24 hours) and apply to logins already open. Five wrong passwords in a row make the app wait 30 seconds, then longer each time (up to 15 minutes).
- **Import:** open **Import**, choose a statement, and read the preview: the bank it detected, the balance check, and how many rows are new and how many you already have. Nothing is written until you confirm. A statement that fails its balance check is never imported by accident: importing it anyway is a separate choice that names the check. A PDF password is used for that import only and is not stored.
- **Look at the data:** **Dashboard** (totals for a month or year, with what is left out and what is waiting for you), **Transactions**, **People & payees**, **Accounts**, **Transfers**, **Recurring**. **Import history** (linked from the Import popup) lists each import and what your statements cover, and can undo an import.
- **Suggestions are never applied by themselves.** Transfers between your own accounts, categories and recurring payments are suggested with the evidence. You accept or reject them, and anything you set by hand is kept when rules run again.
- **Money:** amounts are stored as whole paise and shown with two decimals. Debit and credit are separate columns, with the running balance, as on the bank's own statement.

Supported banks: HDFC, Indian Bank, SBI, Union Bank, Bank of Baroda and Axis (profiles in `backend/banks/`). Adding a bank means adding one YAML file there. Spreadsheets (`.xlsx`, `.xls`, `.csv`) are the main input. Limits per import: 25 MB, 500 PDF pages, 50,000 rows.

## Where things are
| Path | What |
|---|---|
| `fintrack_v2.db` | Your database (SQLite). Made on first run. Ignored by git |
| `uploads/` | A copy of each statement you imported, named by its hash. Ignored by git |
| `backups/` | The copy the app saves before it changes your database's structure (see "Back up and move your data"). Ignored by git |
| `logs/` | The rotating log file `fintrack.log` (see "Logs"). Ignored by git |
| `staging/` | Where a backup or export is built before it is sent; emptied when the app starts. Ignored by git |
| `fintrack_v2.db-lock` | The lock that lets one app process serve a database; it is left behind harmlessly after the app stops |
| `backend/` | The API (`app/`), parsers, bank profiles, migrations, tests |
| `frontend/` | The Angular app |
| `test-data/` | Real statements for checking the parser. Ignored by git; never copied into tests or docs |
| `review/` | Reports from the review tool. Ignored by git |

`FINTRACK_DB_URL` and `FINTRACK_UPLOADS_DIR` point the app at another database or uploads folder. Only one app process can serve a database: a second one refuses to start and says so. The other settings (`FINTRACK_PORT`, `FINTRACK_LOG_LEVEL`, `FINTRACK_LOG_DIR`, `FINTRACK_STAGING_DIR`, `FINTRACK_UPLOAD_QUOTA_BYTES`, `FINTRACK_BREACH_CHECK`, `FINTRACK_COOKIE_SECURE`, `FINTRACK_DEBUG`, `FINTRACK_PARSE_ISOLATED`, `FINTRACK_UI_DIR`) are listed in [backend/app/README.md](backend/app/README.md). Database changes after the first release are small files in `backend/migrations/`, applied automatically the next time the app opens the database; they keep your data.

## Back up and move your data
Open **Settings** in the top-right menu, then **Backup & data**. Nothing there changes your data.

- **Full backup (zip):** the database, every stored statement file and a CSV of all transactions. Keep it private: it holds your password hash and your statements.
- **Sealed backup:** the same zip locked with a passphrase you choose (12 to 256 characters), for a copy kept on a drive or in the cloud. The passphrase is not stored and cannot be recovered. Open it into its zip from `backend/`: `..\.venv\Scripts\python -m app.tools.open_backup fintrack-backup-YYYY-MM-DD.ftbackup`.
- **Transactions (CSV):** one row per transaction, plain rupee amounts, opens in Excel. Transfers are marked, not removed.
- **Export (JSON):** every table with its ids, for moving the data. It has no password hash and no statement files.

FinTrack does not encrypt the database or the statements in `uploads/` on your disk: turn on disk encryption (BitLocker on Windows, FileVault on a Mac). **Erase all data** (Settings, Backup & data) removes every row, stored statement and before-migration copy after you give your password again and type `erase`; the app is then as on a first run. Backups you saved yourself stay, and on an SSD a deleted file can survive in spare blocks that only disk encryption covers.

To restore from a zip: stop the app, unzip it, put `fintrack.db` in the project folder as `fintrack_v2.db` and the `uploads` folder back, and start the app again. Do not overwrite a database you want to keep without copying it first.

Before the app changes the structure of your database, it saves a copy in the `backups` folder beside it (`fintrack_v2.before-v3.<date>_<time>.db`; the last 3 are kept). If an update goes wrong, stop the app, copy the newest of those files over `fintrack_v2.db`, and start the app from the version that matches it. If the copy cannot be made, the app does not change the database and says why.

To load a JSON export into a new, empty database (run from `backend/`):
```
..\.venv\Scripts\python -m app.tools.load_export fintrack-export-YYYY-MM-DD.json [--db PATH]
```
It refuses a database that already has data, and all of it loads or none of it does. Set the password again when you first open the app, and copy `uploads/` back from a zip if you want the original files.

## Forgot the password?
The password cannot be recovered, but it can be replaced from the machine that holds the database. Stop the app, then run from `backend/`:
```
..\.venv\Scripts\python -m app.tools.reset_password [--db PATH]
```
It asks twice for a new password (nothing is shown as you type), ends every login and clears any lockout. Accounts, imports and transactions are not touched. The password is never taken on the command line, so it does not end up in your shell history. The login page lists the same steps under "Forgot your password?".

## Logs
The app writes to its window and to `logs/fintrack.log` (1 MB a file, the last 3 older files kept). Each `/api` request is one line: method, path, status, time and a request id. The query string is never written, nor is the token in a preview path, so what you search for does not reach the log. The id is also sent as `X-Request-Id`, and an unexpected error (500) quotes it, so a failure on screen can be found in the file; the other lines that request caused carry the id in square brackets after the logger name. Logins, failed logins and lockouts, password changes and resets, and the recovery code being turned on or off are logged without any password or code. Set `FINTRACK_LOG_LEVEL` (for example `DEBUG` or `WARNING`) to change the level. The file stays on your computer and is not part of a backup.

## Other tools (run from `backend/`, all print counts only)
```
..\.venv\Scripts\python -m app.tools.review "..\test-data\HDFC.pdf" [--password PW] [--export-golden]
..\.venv\Scripts\python -m app.tools.resolve_parties [--dry-run]
..\.venv\Scripts\python -m app.tools.rules_import [--db PATH] [--file PATH] [--activate] [--dry-run]
..\.venv\Scripts\python -m app.tools.rules_mode [legacy|shadow|db] [--db PATH]
..\.venv\Scripts\python -m app.tools.reload_categories [--db PATH] [--file PATH]
..\.venv\Scripts\python -m app.tools.reimport [folder] [--db PATH]
..\.venv\Scripts\python -m app.tools.measure {transfers|recurring|entities|categories|vocabulary} --db COPY
..\.venv\Scripts\python -m app.tools.load_test [--accounts 10] [--rows 50000] [--people 30] [--series 300] [--migration FILE] [--export] [--load]
..\.venv\Scripts\python -m app.tools.repair_cut_upi_ids [--db PATH] [--dry-run]
..\.venv\Scripts\python -m app.tools.build_password_filter LIST [--out FILE] [--rate 1e-5]
```
- **review:** reads a statement the way the importer does and writes `review/<name>.html` to compare with the original. It takes spreadsheets and PDFs; for a spreadsheet it also compares the footer totals the bank prints with the parsed rows. `--export-golden` writes a draft to `test-data/golden/`; correct it by hand, and `test-real` then holds the parser to it.
- **resolve_parties:** gives rows imported before the People page their payee. `--dry-run` shows what it would change and writes nothing. Run it on a copy first; new imports do this themselves.
- **rules_import:** stores `backend/categories.yaml` (or `--file`) in the database as ruleset v1 and makes it the active one; a second run with the same rules changes nothing, and changed rules are stored as a draft beside the active ruleset. It changes no row's category; the app uses the stored rules once the engine is `db` (see `rules_mode`). `--activate` makes changed rules the active ruleset instead. A file with a problem is refused with its line. `--dry-run` shows what it would store. The database is migrated when the app first opens it, so start the app once before this.
- **rules_mode:** shows or saves the engine that categorises. `shadow` leaves every category as `categories.yaml` makes it and, whenever rows are categorised again (reloading categories), also runs the stored rules over them and writes one log line in `logs/fintrack.log`: how many rows were compared, how many differ, which categories they differ between, and the time it took. Nothing in it names a row. A reload takes about 1 s longer per 20,000 rows. It needs `rules_import` to have run; if you edit `categories.yaml` afterwards, run `rules_import --activate` so the two are compared on the same rules. `db` makes the active stored ruleset the only rules: new imports, reports, filters, the export and the category list all read it, `categories.yaml` is no longer read, and the Rules page can apply a draft to the stored rows. It needs `rules_import` to have run (it is refused without an active ruleset). **Copy your database before you switch** (Settings, Backup, or copy the file with the app stopped); `rules_mode legacy` goes back, after which reloading categories (`POST /api/categories/reload`) puts rows the rules gave back to what `categories.yaml` says and leaves rows you set by hand. Undo any applies on the Rules page first, so the rows return to what they were; the rules you changed in the database are not in `categories.yaml`. `FINTRACK_RULES_ENGINE` overrides the saved choice.
- **reload_categories:** categorises every row again from `categories.yaml`, the same as `POST /api/categories/reload` (there is no button for that in the app). A category you set by hand is kept. In shadow mode it also prints the `rules shadow:` line (rows compared, how many differ, which categories), counts only, so it is what to run for the shadow soak. A file with a problem, or the `db` engine, is refused and nothing changes. The app reads `categories.yaml` when it starts: restart it if you changed the file.
- **reimport:** loads every statement in a folder into a scratch database under `review/`, to check a parser change. It refuses an existing file and never touches your database.
- **measure:** counts how well the suggestions do on a **copy** of your database (`--db` is required). `transfers` gives the matcher's suggested, confirmed and rejected links, the share right (confirmed ÷ decided), the links you made by hand, the share found (the matcher's confirmed links over those plus every transfer it missed: your hand-made links and every "yes" in Possible misses, each counted once), confirmed pairs that carry the same reference number on both rows, and near-miss pairs (same amount, opposite sides, within 3 days, no evidence of being your own money). `recurring` gives the suggested, confirmed and dismissed series, the share wrong (dismissed ÷ decided), the series shown as missed, how many of those are only "missed" because no statement covers the date, the payees whose bill changes amount within 20% and that are in no series, the rows you gave a person by hand (and the rows you set to nobody), the series held under a person, and the groups of one payee's same-amount payments that a person you chose splits in two. It opens the file read-only, prints counts only and saves them to `review/measure-<date>.json`, so you can compare before and after a change. A database from an older app version is refused: open it in the app once first. `entities [--top N]` lists the most frequent UPI IDs (30 by default) with the number of rows each carries, to help pick businesses for the known-business list. It is the one report that prints names, so it goes to the screen only and is never saved; phone-number IDs are counted and not listed. It then shows, for every pattern, alias and keyword in `backend/entities.yaml`, how many rows it catches (a row counts once, for the term that decided it), so a pattern that is too wide or never fires shows up; a broken file is reported there instead. `categories --rules PROPOSED.yaml` runs a proposed categories file over every row of the copy, writes nothing, and counts the rows in each category and the Spends per month (in paise) before and after, how many rows would move from which category to which ("none" is a row with no category), and how many rows you set by hand, which never move; a confirmed transfer and a category left out of spends are in no Spends figure. `vocabulary` lists the words of the counterparty fields of the rows you categorised by hand (never a note, never a payee that is a person, never a word with a digit) that would be right as new keywords, the words your own categories disagree on, and the most common words of rows no rule tagged. Like `entities` it goes to the screen only and is never saved.
- **load_test:** builds a scratch database of invented rows (default 500,000) in a temporary folder and times the import and the screens, including the sidebar's waiting counts and the link screen. Payees have distinct names; `--people` gives the busiest payees' rows to that many people and `--series` sets how many payees are paid monthly. `--migration FILE` times a draft SQL migration on a copy of the finished database. It never touches your database or uploads.
- **repair_cut_upi_ids:** splits payees that an older parser joined through a UPI ID cut short (`2@axl` from `9000000001-2@axl`) and resolves those rows again by the whole ID. A payee or row you set is never changed. `--dry-run` shows the counts and writes nothing. Back the database up first.
- **build_password_filter:** rebuilds the built-in leaked-password filter (`backend/data/weak_passwords.bloom`) from a password list you downloaded yourself (see [backend/data](backend/data/README.md)). It makes no network call and prints counts only. You need it only to refresh the list.

## Tests
- Run only what you changed: `.\tasks.ps1 test-impact app/sheets.py` (the tests that import those files), `.\tasks.ps1 test-backend core` (one area folder: `core`, `importers`, `tools`, `api`, `repo`), `.\tasks.ps1 test-frontend dashboard`.
- `.\tasks.ps1 test`: the whole backend and frontend suites. Run it before you rely on a change.
- Backend tests use invented statements generated in `backend/tests/fixtures`; `.\tasks.ps1 fixtures` writes them to `backend/tests/fixtures/out/` so you can open them. Tests marked `xfail(strict)` pin known parser bugs.
- `.\tasks.ps1 test-real`: only the golden files you made from real statements; skipped if there are none.

`.\tasks.ps1` with no target lists every target. A `Makefile` has the same targets for systems with `make` (`make run` builds the UI and serves it on :8000). Linux is tested in CI; macOS is not: the memory cap on the statement-reading child (`RLIMIT_AS`) may not apply there.

## For development
`.\tasks.ps1 dev-api` serves the API on http://127.0.0.1:8000 and `.\tasks.ps1 dev-ui` serves the Angular dev server on http://localhost:4300 (set in `frontend/angular.json`), which proxies `/api` to the API. Check that ports 4300 and 8000 are free first, and do not run `run` and `dev-api` at once.

Module notes for contributors: [backend/app](backend/app/README.md) (core parsing and rules), [backend/app/repo](backend/app/repo/README.md) (all SQL), [backend/app/services](backend/app/services/README.md) (business rules), [backend/app/api](backend/app/api/README.md) (HTTP routers), [backend/app/tools](backend/app/tools/README.md) (command-line tools), [backend/tests](backend/tests/README.md) (test suites), [backend/data](backend/data/README.md) (the leaked-password filter), [frontend](frontend/README.md) (screens), [frontend/e2e](frontend/e2e/README.md) (browser smoke test). What changed and when: [CHANGELOG.md](CHANGELOG.md).

### Stored statement space

Original statements have a 1 GiB total storage limit by default. Set `FINTRACK_UPLOAD_QUOTA_BYTES` to a non-negative integer byte count before starting FinTrack to change it. Identical files count once. Lowering the limit never deletes existing statements; it blocks new unique files until space is available.
Settings > Backup & data shows usage and lets you **Delete stored statements** after typing `delete`. This removes original files only: transactions, accounts and import history stay. Save a backup first if you want to keep originals. The limit excludes the database, backups and temporary download copies.
