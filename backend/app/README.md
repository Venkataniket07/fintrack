# backend/app: core

Pure parsing and rules for bank statements. No database access and no HTTP here; `repo/`, `services/` and
`api/` build on these modules. The app wiring lives in `main.py` and `config.py`.

## Structure
| Module | Purpose |
|---|---|
| `parsers.py` | Entry point `parse_file()`: dispatches by type; generic column detection for banks with no profile |
| `sheets.py` | Spreadsheets read with a bank profile (`backend/banks/*.yaml`): rows, footer controls, checks |
| `pdf_layout.py` | PDFs read by column position from positioned words |
| `pdf_ocr.py` | LiteParse fallback for PDF text and local OCR |
| `header.py` | Holder name, masked account number, period, SBI MOD balance from the header block |
| `chain.py`, `checks.py` | Row order from the running balance; balance breaks and row flags. Every path compares to the paisa: frames without integer paise (a ruled-table PDF, a bank with no profile) have their rupee floats turned into paise first, so a 1-paisa break is found there too |
| `money.py` | Cell text to integer paise via `Decimal`, refusing an amount above `MAX_PAISE` (10^13); Indian and plain formatting |
| `narration.py` | Channel, cleaned counterparty name, VPA and account number from a narration. In the `UPI-` layout a name can span fields, but stops at a UPI ID the bank cut short before the "@" (`HANDLE.TEXT`), so a changed statement format does not make a second payee |
| `categorize.py` | The legacy `backend/categories.yaml` loader and matcher: the default a new database is seeded from, the reference the parity tests hold the rules engine to, and what the measure and review tools use. Rows are categorised by the stored ruleset (`services/active_rules.py`) |
| `rules/` | The condition language, rulesets and engine that will replace the rule matching in `categorize.py`; not wired into the app yet. See [rules/README.md](rules/README.md) |
| `entities.py` | Loads `backend/entities.yaml`, the hand-edited list of known businesses, and matches a narration to one (`match_entity`, `business_key`) |
| `names.py` | How close two names are (`fit`): the same after cleaning, the same words reordered, initials or one typo, or only the first name; `suggest_pairs` lists payees of the same kind that may be one (level 1 and 2 only; the user's own party never pairs), comparing only names that share a block key (same words, same initials with a full word, one letter apart): 0.23 s at 3,000 payees, where every name against every other took 54 s; a block of more than `MAX_BLOCK` (50) payees, one name given to hundreds, is skipped, because its pairs grow with the square (3,000 same-name payees took over 100 s). A reason to ask the user, never a decision |
| `password_strength.py` | `weak(password)`: a new password on a short built-in list of well-known choices (compared lower case, without spaces, hyphens, underscores or dots) or built from fewer than 5 different characters, or in `data/weak_passwords.bloom`, a filter of 683,295 leaked passwords of 12 or more characters (2 MB, 5 ms to load, checked in 11 µs). No network here (`breach_online` is the online addition, and this list is its backup). The filter can, about once in 100,000 passwords, refuse one that never leaked; a missing or damaged file is logged and the other rules still run |
| `breach_online.py` | `seen(password)`: how many times Have I Been Pwned lists a new password, or `None` when it could not ask. The one network call: only the first 5 characters of the SHA-1 go out (`/range/<5>`, `Add-Padding`, client name "FinTrack"), the match is made here; 3 s per connect or read and 6 s in all, a redirect or an answer over 2 MiB is refused, and after any failure the network is left alone for 5 minutes. `FINTRACK_BREACH_CHECK=off` never goes online. Used by `services/auth._new_hash` after the local rules, so a password the local list refuses never leaves the machine |
| `bloom.py` | A Bloom filter on the standard library (blake2b positions, so a file reads the same on any machine): `add`, `in`, `to_bytes`, `from_bytes`. It holds bits, not the text, so the leaked-password list ships without the list |
| `rules_file.py` | The safe loader for hand-edited rules files: the parsed rules, or a `FileProblem` with the line and reason |
| `dedupe.py` | File hash and the per-account row identity used to skip rows already imported |
| `transfer_match.py` | Scores debit/credit pairs that may be the user's own transfer; `near_misses` finds pairs that fit every rule but have no evidence |
| `recurring.py` | Detects repeating payments and their next due date; finds payees whose bill changes amount; `score` rates a series from 0 to 100 with the points of each reason; the days a missed payment could have fallen on; `occurrences` gives each expected payment a state (paid, due, missed, upcoming, or no statement when a statement does not cover every day it could have fallen on) |
| `coverage.py` | Which dates an account's statements cover, and the gaps |
| `storage.py` | Original statement files on disk, one per sha256 |
| `config.py` | Host, paths, login and import limits (env overrides `FINTRACK_*`; `FINTRACK_DEBUG=1` serves the API docs, `FINTRACK_COOKIE_SECURE=1` is for https) |
| `isolated.py` | `run(fn, args, timeout=, memory=)`: a function on untrusted input in a spawned child that is killed at a deadline, when the owner cancels, or when it stops reporting; memory capped by a Windows job object (`RLIMIT_AS` elsewhere); at most `PARSE_MAX_CONCURRENT` children at once. It starts in about 1.8 s, mostly imports |
| `backup_crypt.py` | `seal` and `open_sealed`: a backup file locked with a passphrase (AES-256-GCM in 1 MiB chunks, key from scrypt at 128 MiB; a cut, reordered or changed file fails to open; a wrong passphrase and a damaged file give the same answer) |
| `process_lock.py` | An exclusive lock on `<database>-lock` for the life of the app, so one process serves a database (held previews, jobs and rules live in memory) |
| `version.py` | The version string (`/api/health` reports it, the About dialog shows it) |
| `body_limit.py`, `security_headers.py` | Pure ASGI middleware: the request-size cap, and the security headers on every answer |
| `logs.py` | Log setup (console and a rotating file in `logs/`; `FINTRACK_LOG_LEVEL`, `FINTRACK_LOG_DIR`) and the access middleware: one line per `/api` request with the path but never the query string, a request id also sent as `X-Request-Id` and quoted by a 500. Every other line a request causes carries the same id in square brackets (`request_id_var`; `-` outside a request, and in a thread a request starts for itself), so a failed step is tied to its request. uvicorn's own access log is off because it prints `?q=` |

## Import flow
1. `parsers.parse_file()`: a PDF goes to `pdf_layout` (the ruled-table reader only if that finds no rows). If these readers cannot read the PDF or find any transactions, LiteParse tries to recover words and their positions, using locally installed OCR models when available. The recovered words go through `pdf_layout` and the usual preview checks. A scan or photo with no recoverable rows returns `no_text`.
   A spreadsheet goes to `sheets.read_statement()`. If no profile matches, the generic reader takes over.
   When it does but the header text still hits a profile's `detect` patterns, the frame carries
   `attrs["layout_changed"]` (that bank's name) and the preview warns that the bank's columns have changed.
   The generic reader names banks exactly as the profiles do (`parsers.BANKS`), so either path finds the same account.
2. `chain` puts the rows oldest first: newest-first files are reversed, and the rows within a day are
   reordered until the balances chain. `checks` flags any row that still breaks.
3. `parsers.paise_rows()` gives the exact rows that the services preview, dedupe (`dedupe_key`) and commit.
4. The commit categorizes each row (`narration` → `categorize`). Post-import hooks (`services/hooks.py`) then resolve counterparties,
   link people, suggest transfers (`transfer_match`) and detect recurring series (`recurring`), in that order.

## Data dependencies
- `backend/data/weak_passwords.bloom`: the leaked-password filter read by `password_strength`; it is the offline backup of the online check and stays a snapshot of its source list. Built from a list you download, not by the app; see `backend/data/README.md` and `python -m app.tools.build_password_filter`.
- `backend/banks/*.yaml`: one profile per bank (`detect` patterns, columns, date format, PDF and header hints).
  Adding a bank means adding a profile. Three keys are for a layout that needs them: `pdf_branch` (a branch code is printed
  after the balance, so it is not an amount) and `footer_rows` (the statement ends with TRANSACTION TOTAL and CLOSING BALANCE
  rows or lines, which are checked against the rows like a summary block); Axis uses both. A zero printed as `.00` is read as 0.
  The Axis PDF layout is confirmed against netbanking PDFs, where the branch code starts within a word space of the balance
  (`pdf_layout.candidate` takes it off before the cells are made). Its spreadsheet column names are not confirmed: no real
  spreadsheet export has been seen.
  Union Bank's PDF names a row's side with a `(Dr)`/`(Cr)` suffix, and the two sides can print at different x positions, so
  the suffix is read whether the layout has one amount column or three. Some Union statements wrap the date over two lines
  (`dd-mm-` above the figures, `yyyy` below); `pdf_layout.join_split_dates` makes those three lines one before rows are read.
- `backend/categories.yaml`: categories, tried top to bottom, first match wins. `fund_transfers` is last: it takes every NEFT, RTGS or IMPS debit that no keyword matched, until the user confirms it as a transfer. A one-word keyword is looked up among the row's words and a phrase is searched for in its text (`Categories.rules`), so a reload of 100,000 rows no longer scans every keyword per row. The file is read once, when a database has no ruleset (a new one, one restored from a backup without one, one erased): its categories and keywords become ruleset v1, the default. After that the stored ruleset is the rules and the file is not read; change rules on the Rules page. A file with a mistake stops that first read with its line and changes nothing; `python -m app.tools.rules_import` stores an edited file as a draft. So an edit to the file (for example, `credit_card_payment` no longer has the bare word `billpay`, only `card billpay`, `billpay card` and `billpay cc`) changes only databases seeded afterwards: an installation with an active ruleset keeps its rules and its categorised rows until a new ruleset version is published and run.
- `backend/entities.yaml`: known businesses (`key`, `name`, `type`, `vpa_patterns`, `keywords`, `aliases`; the file's
  header explains each). Read once at startup through the same safe loader: a mistake sets the whole list aside, logs
  the line, and the app runs without it (rows resolve by their own clues). Restart the app to apply an edit. Each
  `vpa_patterns` entry (wildcards for the part before "@") needs at least 4 letters, and a pattern, keyword or alias
  may belong to one business only.
  A narration is matched pure and in this order: a pattern against the part of the UPI ID before "@", then the
  whole payee name against an alias or the business's own name, then a keyword as whole words inside the payee name.
  Within one kind the first business in the file wins; the note never counts.

## Gotchas
- Money never passes through float on the profile and column-position paths. Floats appear only in the
  generic spreadsheet fallback and the ruled-table PDF reader, turned to paise in `paise_rows()` through
  `money.to_paise`, so an amount past the ceiling, or one with a third decimal, is an unreadable row, not a rounded one.
- A row dated before 1990 or more than a year ahead (`config.FIRST_ROW_DATE`) makes the file unreadable: such a date
  is a misread, and one far in the future would break the recurring-payment calendar.
- A statement is read in a child process (`isolated.py`, from `services/preview.py`), because a hostile PDF can make
  pdfminer expand a font table or a form for ever and nothing inside the process can stop that. The child has
  `PARSE_MEMORY_BYTES` (2 GB) and `PARSE_TIMEOUT_SECONDS` (120; a background read has 900 but must report a page every 60 s). Before
  that work, a sheet over `MAX_GRID_ROWS`/`MAX_GRID_COLUMNS`/`MAX_GRID_CELLS` (a lone cell far down a sheet pads every cell before it), an
  xlsx that unzips past `MAX_INFLATED_BYTES` and a PDF stream that inflates past `MAX_STREAM_BYTES` (pdfminer's `zlib` is
  swapped for a capped one) are refused with a typed error. `FINTRACK_PARSE_ISOLATED=0` reads in-process. Not covered:
  `pdf_page_count` opens the PDF in the server to decide between a direct and a background read (it reads the page tree, not the pages).
- The file extension is never trusted, and the bank is taken from the header text, never from a narration:
  narrations carry other banks' IFSCs.
- Text from a file is untrusted. A narration over 1,000 characters (`narration.MAX_NARRATION`) is stored cut and
  flagged `long-narration`; `narration.parse` reads no more than that; a payee made from a narration has a name of
  at most 100 characters. Patterns that read file text are bounded or anchored, because an open-ended run is
  rescanned from every start; `tests/core/test_hostile_text.py` runs a megabyte of each shape through all of them.
  The commit parses narrations before it opens the write transaction.
- Category rules see the bank's text about the counterparty only. The user's note never decides a category,
  and manual choices are never re-run.
- Transfers need evidence that the money is the user's own (own name, VPA or the other account's number). An own VPA is one on the user's party or one they own in the
  clue-owner list; a person's is never evidence.
  Amount and date alone are not enough. Every matcher and detector only suggests; the user confirms.
- `config` values marked "read at call time" are read on each use, so tests can lower them.

## Environment settings
All are optional and read in `config.py` (the log level in `logs.py`). The host is fixed at 127.0.0.1 and cannot be set.

| Variable | Default | Effect |
|---|---|---|
| `FINTRACK_PORT` | `8000` | Port of the API and the built UI |
| `FINTRACK_DB_URL` | `sqlite:///<project>/fintrack_v2.db` | The database. The process lock is the file `<database>-lock` beside it |
| `FINTRACK_UPLOADS_DIR` | `<project>/uploads` | Stored original statements |
| `FINTRACK_UPLOAD_QUOTA_BYTES` | 1 GiB | Cap on retained originals; see "Stored statement quota" |
| `FINTRACK_STAGING_DIR` | `<project>/staging` | Where backups and exports are built; emptied at startup |
| `FINTRACK_LOG_DIR` | `<project>/logs` | Rotating `fintrack.log` (1 MB, 3 older files kept). An unwritable folder costs the file, not the start |
| `FINTRACK_LOG_LEVEL` | `INFO` | Level of the `app` logger; an unknown name means INFO |
| `FINTRACK_BREACH_CHECK` | `auto` | `off` never makes the online leaked-password lookup; anything but `auto` or `off` stops the start |
| `FINTRACK_COOKIE_SECURE` | unset | `1` when served over https: the cookie becomes Secure with the `__Host-` prefix |
| `FINTRACK_DEBUG` | unset | `1` serves the OpenAPI schema and Swagger page at `/api/docs` |
| `FINTRACK_PARSE_ISOLATED` | `1` | `0` reads statements in the server process instead of a child, for a machine that cannot confine one |
| `FINTRACK_UI_DIR` | `frontend/dist/frontend/browser` | The built UI to serve |

## Stored statement quota

`FINTRACK_UPLOAD_QUOTA_BYTES` caps retained originals (default 1 GiB; non-negative integer bytes).
`storage.usage()` counts actual hash-named files, including orphan originals, once each. Unrelated files and unfinished `.part` files are excluded; startup removes unfinished writes. Existing originals remain usable even above a lowered limit; new unique files are refused before writing. No automatic eviction.
`storage.access()` serializes storage writes, import persistence/rollback, deletion and backup snapshots in the single server process. Acquire it before a database write transaction. The quota excludes the database, backups, staging and in-memory previews.
