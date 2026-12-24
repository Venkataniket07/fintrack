# Changelog

What changed for someone who uses or develops FinTrack, newest first. Detail is in `git log` and in each module's
README. The version is `backend/app/version.py` (shown in Settings, About). Nothing is released yet, so everything
sits under 0.1.0.

## 0.1.0 (not released)

### Import a statement (UI redesign, phase 4)
- The popup shows three steps, takes dropped files, has a Back button and asks before losing a file that is waiting for your answer.
- Each file shows its balance check first. The result has "Undo import", which asks before removing anything.
- On a phone the table of rows that break the balance is no longer cut off.

### Accounts page (UI redesign, phase 4)
- Each account is a card with its balance, type and statement dates, and a bar that shows and names the days no statement covers.
- "Is this your name?" comes first while a name is waiting for an answer.

### Rules page (UI redesign, phase 3)
- Popups on a phone have round corners at the bottom as well as the top, and the Transaction details no longer draw a box around their title.
- The rule and category forms ask before Escape, Close, Cancel or a click outside loses what was typed.
- Keyboard focus stays on the page after saving a rule, applying and discarding a draft.
- Each rule is a card that reads as a sentence, with its place in the order it is tried; a long list of words opens with "+n more", and the rule's name is under Details. Tests of one field say "any of the words" or "all of the words".
- "Run rules" is now "Preview a run": it only ever showed what would change.
- The page says how a transaction gets its category.
- Applying now asks first. A preview says your hand-set categories are not touched and accounts for every move, the rule form says where the rule would be tried, and Preview and History are readable on a phone.

### Overview page (UI redesign, phase 3)
- The comparison with the period before is read again after rows are changed from the page, so it no longer goes out of date.
- On a phone, the folded "not counted" figure adds both the debits and the credits of a category left out of the totals, not only the larger side.
- The Dashboard is now the Overview: the amount spent as the headline with a warning under it when statements are missing, then income, invested and left over, then what needs you, the ranked categories, the months, what is left out and the statements imported. On a phone the summary comes first and the long cards fold.
- Where the income went is shown as a share of income. When more went out than came in, the excess is the part past the 100% line, not a share of its own; with no income only amounts are shown.
- A change from the earlier period is coloured good or bad only when both periods are fully covered by statements and are the same length, or are whole calendar months (October against November); otherwise it is neutral with the reason, and money put in is never coloured.
- `GET /api/reports/monthly` adds `days`, `covered_days` and `coverage` (`full`, `partial`, `none`) to each month. A month with no statement is hatched in the chart, not drawn as zero spending; the highest, lowest and average count only months every day of which is covered.
- A failed refresh keeps the figures and says when and for what they were loaded; a failed first load shows only the failure. A failure sentence is shown only when the API wrote it (`{code, message}`); a bare string from a proxy is left out.
- A share too small for one decimal reads "<0.1%" instead of "0.0%". The month in the period selector is never cut on a phone.

### New application shell (UI redesign, phase 3)
- A 64 px icon-only navigation rail replaces the labelled sidebar from 760 px up; names show as tooltips on hover and keyboard focus, and Overview is now an item. The top bar has the search box (Ctrl K focuses it), an Import statement button and the account menu.
- On a phone there is a bottom bar (Overview, Transactions, Rules, More); More opens a bottom sheet with the other pages, Import statement, Settings, Log out and the API status. Search is now available on a phone too.
- Waiting-suggestion counts show on the rail icons and in the More sheet.

### Design tokens (UI redesign, phase 2; no visible change)
- The colour, type, space and radius tokens are split into primitives, semantic names and the legacy names the current screens use (`frontend/src/styles/tokens/`). Every old name keeps its value; the new semantic names, the six chart category colours and the SCSS breakpoint variables are there for the redesigned screens.
- `categoryColour(key)` maps a spending category to one of six colour families, or Other; a spec compares the table with `backend/categories.yaml`.
- The global reduced-motion switch is replaced by per-stylesheet rules, so opacity and colour feedback still shows for people who ask for less motion.
- IBM Plex Serif (400, bundled locally via `@fontsource/ibm-plex-serif`) is the display face for hero figures and summary headings, as `--ft-font-display`; no screen uses it yet.
- `npm run check:contrast` also checks the semantic tokens on the four new surfaces.

### Browser test infrastructure (UI redesign, phase 0; no visible change)
- `@playwright/test` and `axe-core` are development dependencies (nothing ships in the app). The production build is byte-identical to the one before.
- `npm run test:ui` runs the Playwright projects in `frontend/e2e/` against a seeded scratch server with invented data: `layout` (no horizontal overflow at four widths, amounts never clipped, readable transaction rows, touch targets reported), `a11y` (axe-core on every route at two widths), and `smoke`. `npm run test:smoke` runs the login, import and undo smoke test as a Playwright spec; `npm run test:e2e` still runs the original one.
- Today's layout defects are listed in `KNOWN_DEFECTS` in `frontend/e2e/layout.pw.ts` and skipped with `test.fixme`; any other failure turns the run red. The scratch server's clock is frozen so screenshots and layout do not depend on the date.
- `npm run check:contrast` checks the colour tokens against the contrast thresholds; a unit spec fails on a literal colour outside the tokens.
- A `visual` project takes 12 screenshots (six screens, two widths, nothing masked); baselines are made on CI only. A `ui-checks` job is configured to run these checks in CI; it has not run there yet.

### Rules engine (groundwork)
- `backend/app/rules/`: a validated condition language (no regular expressions), rulesets, the facts of a row and an engine with priority, refund and confirmed-transfer behaviour, held to the legacy engine by the recorded corpus and by generated narrations. Nothing in the app calls it yet, so categories do not change.
- Migration 020 adds the tables for versioned rulesets and rule runs (`ruleset`, `ruleset_category`, `ruleset_rule`, `rule_run`, `rule_run_change`), and `repo/rules.py` reads and writes them. The tables start empty and nothing in the app uses them yet, so categories do not change. They are in the JSON export and in erase. The database is migrated the next time the app opens it, after a before-migration copy; the previous app version cannot open a migrated file.
- `python -m app.tools.rules_import` stores `categories.yaml` as the database's ruleset v1 (active). A second run changes nothing; changed rules while another ruleset is active are stored as a draft; a bad file is refused with its line; stored rows keep their categories, and those whose category the rules lack are counted. Nothing in the app uses the stored rules yet.
- Rules are stored in the database and categorise everything: new imports, rows given back to the rules, confirmed transfers, reports, the transaction filters, recurring, the CSV export and the category list all read the active ruleset, and `categories.yaml` is no longer read while the app runs. It is the default a database starts with: a new one, one restored from a backup that had no ruleset, or one just erased is given it as ruleset v1 at the first use (a default file with a mistake stops that with its line and changes nothing). Rules are changed on the Rules page (Preview, then Apply, which can be undone); `python -m app.tools.rules_import` stores an edited file as a draft. A rule that reads the account sees the account of the import, including one the import creates.
- Services for moving rows onto a ruleset (`services/rules.py`, `services/rules_apply.py`): a draft is copied from the active ruleset, edited and activated; a preview lists what a draft would change; an apply follows one preview in chunks of 1,000 rows (setting `rules_apply_chunk`), changing a row only if it is still as the preview saw it, never a row set by hand; a stopped or failed apply is resumed from its cursor; an undo reverses an apply where rows are unchanged since and lists the rest; a run left running by a stop of the app is marked failed at the next start so it can be resumed. Nothing in the app calls them yet (the API is the next step), so categories do not change.
- A Rules page (Set up, after Accounts): the rules in use and, beside them, the one draft they are changed in, shown as what it changes from the rules in use. A rule is added or changed in a form (name, order, category, tests, refund); a rule in use is copied into the draft, never edited. A preview says how many transactions the draft would change, the biggest moves and every change by row; History lists applies and undos with Undo and Continue, and earlier versions to copy back into the draft.
- A second draft ruleset is refused while one is open (409 `draft_exists`): activating a draft copied from replaced rules would have dropped what the other brought in. A discarded or activated draft leaves room for the next.
- `/api/rules`: the active ruleset and its status, rulesets with their content, drafts (copy, edit with the revision read, discard), activation, a preview of what a draft would change, runs with their change logs, and apply, undo, resume and cancel.
- `python -m app.tools.rules_export --out FILE` writes the active ruleset (or `--version N`) to a JSON file, a copy of your rules outside the database, with nothing from any transaction. It will not overwrite a file.
- The change lists in Preview and History say which rule decided each change, by its name, and `GET /api/rules/runs/{id}/changes` returns it as `rule`.
- The Rules page picks between the rules in use and the draft with chips, as People and Transfers do; the Draft chip shows how many changes wait in it, and saving a rule or coming back from Preview or History opens the draft.
- The Add rule form draws its choices in the app's own dropdown, as every other form does, instead of the browser's.
- `GET /api/categories` lists each category's key, label, kind and whether it is left out of spend; `POST /api/categories/reload`, `GET /api/categories/problem`, the `rules_mode` and `reload_categories` tools, `FINTRACK_RULES_ENGINE`, `FINTRACK_RULES_APPLY` and the "rules file problem" banner are gone, because there is no file to reload or to have a problem.
- A commit that a deferred foreign key refuses now rolls the transaction back instead of leaving it open.
- `hypothesis` is a development dependency, for property tests.

### Background jobs (groundwork)
- Migration 021 adds a job queue to the database (`job`, `job_event`) and `repo/jobs.py` reads and writes it: a job is claimed by one worker at a time under a lease, a worker that lost its lease can change nothing, every change of state is recorded, and a key keeps one piece of work from being queued twice. Nothing enqueues or runs jobs yet, so the app behaves as before; the queue is not part of the JSON export, and Erase all data clears it.

- The job workers (`services/jobs.py`): handlers do their work in chunks that commit together with a check that the job is still held, a cancel or a shutdown is noticed between chunks, a job handed back at shutdown runs again at the next start, and a failure is recorded by its kind only. The app starts and stops the workers, and makes no thread while no kind of job has a handler, so nothing changes yet.
- Retries and recovery for the job workers: a failed attempt waits 5 s, doubling each time up to 5 minutes (with jitter), until the job's attempts run out and it is dead; a job whose worker disappeared is taken back when its lease ends, and at startup every job a previous run left running is taken back, so one that keeps crashing the app ends up dead instead of looping. Cancel and retry are available to the code that will call them. Still nothing enqueues jobs.
- Repeating work (migration 022, `services/schedules.py`): a schedule runs a kind of job every so many seconds or at a time of day (UTC); a slot is taken by one tick only, runs never pile up, and after the app was closed the slots that passed are caught up once at startup under the schedule's policy (skip, run once, or run the latest few). The first schedule is a daily clean-up of finished jobs older than 30 days, so the app now starts one worker thread; the schedules are not part of the JSON export.
- The steps after an import run as a job in the queue instead of a background thread. A job survives a stop or a crash, a step that failed is tried again after a wait and only the steps that had not finished run again, and every attempt is recorded. The import's status route answers as before. The steps after an undo of an import (transfer suggestions and recurring payments looked at again) are a job too, so an undo answers before they finish and suggestions refresh a moment later. The `jobs_after_import` setting and `FINTRACK_JOBS_AFTER_IMPORT` are gone (a saved value is ignored), and `python -m app.tools.jobs_mode` now takes `rules_apply` only. A startup after an upgrade adds a job for any import whose steps had not finished.
- Applying, resuming and undoing a ruleset can run as a job too (`python -m app.tools.jobs_mode rules_apply jobs`; the default, `request`, is unchanged): the request activates the draft and starts the run and a job moves the rows chunk by chunk, so a stop or a crash carries on from where the run's cursor was, and a cancel or a failure leaves the run cancelled or failed to be resumed, as now. The Rules page does not show progress yet, so the setting is left at `request` until it does.
- `/api/jobs`: the queue as a page can read it: jobs newest first with a count for every state (filter by state and kind), what each one is in words and how far it has got (rows checked out of the rows in the preview for a rules job, steps finished for the steps after an import), one job's history, cancel (a waiting job stops at once, a running one is asked to stop) and retry (a job that gave up or was stopped; a rules job is resumed on the Rules page instead), and the schedules with an on/off switch. A failure shows its kind only.
- A Jobs page (Set up, after Rules) and a Schedules page: the background work with its state, progress and tries, a job's history, Stop (it asks first) and Try again, the schedules with an On switch, and a note when the app is not running workers. It loads again by itself while something runs.
- The Rules pages show how far an apply or undo has got when it runs as a job (`jobs_rules_apply` set to `jobs`): the transactions checked out of those in the preview, the time left, a Stop and a link to the job. Preview, History and the Rules page each follow it, History picks up one that is already running when it opens, and a stop or failure sends the person to Continue or Undo in History. With the default flag nothing changes.

### Passwords and sign-in
- New passwords need 12 to 256 characters and may not be a well-known one or have fewer than 5 different characters. Passwords already set still log in.
- New passwords are checked against an offline filter of 683,295 leaked passwords built into the app (`backend/data/weak_passwords.bloom`, rebuilt with `app.tools.build_password_filter`).
- When the computer is online, a new password is also looked up on Have I Been Pwned by the first 5 characters of its SHA-1 only. This is the app's one network call; `FINTRACK_BREACH_CHECK=off` never makes it, and the offline filter decides alone when the service cannot be reached. The reasoning is in the decision note `docs/adr/0001-online-password-check.md`.
- First setup needs a one-time code printed where the app was started, so another user of the same computer cannot take the app over. The trust boundary is written in the README.
- The login lockout counts an attempt before it checks the password, so parallel guesses cannot beat the limit.
- Recovery code, idle and absolute session limits (Settings), and a login box over the page when a read is refused.

### Data safety
- A backup sealed with a passphrase (`.ftbackup`, AES-256-GCM), `app.tools.open_backup` to open it, and **Erase all data**.
- Backups and exports are built in a `staging/` folder that is emptied at start, not the shared temp folder.
- Retained statements have a quota (1 GiB, `FINTRACK_UPLOAD_QUOTA_BYTES`), with usage and **Delete stored statements** in Settings.
- One process serves a database: a lock file makes a second one refuse to start.
- A write transaction takes the write lock at its start and waits up to 10 seconds; a longer wait answers 503 `database_busy`.
- Before a migration runs, the database is copied to `backups/` (the last 3 are kept). Migrations 016 to 019 are new (see "Database").
- The steps after an import (payees, transfer and recurring suggestions) run in the background, one import at a time, so the commit answers as soon as the rows are in instead of after the matcher and the detector. The result says `steps: running`, `GET /api/imports/{id}/steps` says when they are `done` or `failed`, and the popup says the suggestions are still being worked out; the pages read again when they are ready, and a note says if a step did not finish and that it runs again at the next start.
- Small fixes: "Narration copied." is only said when the clipboard took it; a window that cannot be fetched (the app was rebuilt) says so instead of the button doing nothing; an Undo pressed from the small note after leaving the Transfers page no longer raises an error; and the review count on Transactions can no longer be overwritten by a slow answer for a filter that was left.
- Held previews are capped by an estimate of their memory (file plus a cost per parsed row), not by file size alone, so a few very long statements cannot hold gigabytes while waiting to be imported.
- A preview token buys one commit. The steps after an import are recorded as finished (`import.hooks_done_at`) and run at the next start for an import they were cut short on.

### Importing statements
- A statement is read in a child process with time and memory limits; oversized sheets, zip members and PDF streams are refused.
- A client timeout, Stop reading, and focus handling in the Import popup.
- A PDF with no text is reported as looking scanned (`no_text`).
- Union Bank PDFs read when debits and credits print apart, with the `(Dr)`/`(Cr)` suffix, or when a date wraps over two lines.
- Narrations over 1,000 characters are stored cut and flagged; amounts go through exact money with a ceiling; rows dated before 1990 or more than a year ahead make a file unreadable.
- Axis Bank profile (ruled-table PDF and spreadsheet).
- The balance check finds a 1-paisa break in files read without exact money (a ruled-table PDF, a bank with no profile); it used to miss about half of them.
- The after-import and after-undo steps are listed in one place, `services/hooks.py`, in the order they run (payees, people, transfers, recurring). Before, each service added itself when it was imported, so a tool that imported only some of them ran fewer steps and the README named a different order.

### Speed
- Transaction text search and narration lookups use a trigram full-text index; a list page's count and sum are one query.
- The transfer matcher reads only the rows it can use, through a new amount-and-date index (a 100,000-row history went from 17 s to under 1 s for that step).
- An undo no longer reads every transaction while it holds the write lock: the rows a removed transfer leaves as Self transfer are picked in SQL (that read took about 2.3 s of the lock on a 100,000-row scratch history; the new query is not timed).
- A category reload is 45% faster, the recurring detector 50% faster, and `narration.parse` 18% faster.
- The Recurring list is paged: the API takes `limit`/`offset` and returns `total`, and the page says how many are shown of all and has **Show more**.
- Payee blocks over 50 are skipped in name suggestions, and the sidebar counts are read one request at a time.

### Operations
- Every log line a request causes, not only its access line, carries the request's id in square brackets (`-` outside a request), so a failed step can be tied to the request that started it.
- Logging: a level from `FINTRACK_LOG_LEVEL`, a rotating file in `logs/`, one access line per `/api` request with no query string and a request id (also `X-Request-Id`, quoted by a 500), and lines for logins and password changes.
- Security headers on every response; the API docs are served only with `FINTRACK_DEBUG=1`; `/api/health` checks the database and reports the version; the cookie is Secure behind https (`FINTRACK_COOKIE_SECURE=1`).
- Request fields have size limits, and every `/api` route has a body-size cap.
- `backend/requirements-lock.txt` pins every package; a GitHub Actions workflow runs the backend and frontend suites on Windows and Linux and a browser smoke test on Linux. It has not run on a pushed commit yet.
- `make` finds the venv Python on Linux and has `run` and `build-ui`.

### Interface
- Accessibility: heading levels, a legend role, names that start with their visible text, quick ranges as a toolbar, popups marked modal.
- People & payees no longer flashes to a loading skeleton after a link, an undone link or merge, or marking a payee as yours: the list is read again behind what is on screen.
- **Back to automatic.** A category you chose for a row can be given back to the rules with one button in the row's details; the row takes the category the rules say now and a later rules run treats it like any other. Person choices are not covered.
- **Undo for a No.** A No on a possible miss, and a No on an own-payee offer, now has Undo in the small note: the pair or payee is asked about again. New routes `POST /api/transfers/possible-misses/answer/undo` and `POST /api/transfers/own-payees/answer/undo`; the own-payee answer now also returns the `alias_ids` its No was kept for. A Yes is undone as before (unlink, or Undo for a marked payee).
- A bulk apply of a person to similar rows, or its Undo, refreshes the open row's Past payments, and deleting stored statements refreshes History, so neither keeps showing what it showed before.
- The session warning says the time really left, and that the session may have ended at zero.
- Settings is a popup with Backup & data and About; the sidebar shows how many suggestions wait.
- Pages follow the mockup: Dashboard, Transactions, People & payees, Accounts, Transfers, Recurring, Import.
- A row whose category is no longer in `categories.yaml` (renamed, removed, or the file failed to load) is no longer counted as spend or income. The Dashboard lists it as "Unknown category: key", waiting and opening its rows, and a rules reload says how many hand-set rows are in that state (`unknown_key`).
- Show more on the Transactions page no longer skips a row after a row on screen was edited and left the filter.
- Dates taken from a timestamp (import history, transfers, accounts, settings) are the viewer's own day, not the UTC day: an event at 01:00 in India no longer shows the day before.
- Undoing an import refreshes the sidebar counts for Transfers, Recurring and People.
- The Accounts and People pages no longer repeat an old "Saved ...", "Renamed ..." or "Merged ..." note when they are opened again, and say it again when the same words come twice. The People page's fixed note line is gone; the small note at the bottom says it, as on the other pages.
- The small note puts its words on the page afresh when the same message comes while it is up, so a screen reader reads it again.
- Closing the Import popup while a file is being saved no longer loses the refresh and the summary: they come when the file is saved, and a refusal then is said in the small note.
- People (May be one, Recent links) and Accounts (Is this payee you?, Your payees) say they are loading instead of "nothing here" while a list is on its way, and a Recent links list that could not be read says so with a Retry.
- A list that could not load (totals, transactions, people, accounts, transfers, recurring, history, settings and others) says why when the API said: "busy, try again" or the fault's reference. It no longer always says to check that the API is running.
- Every API refusal now has `detail` = `{code, message}`: the plain-sentence ones (sign-in, accounts, categories, settings, unknown paths) are wrapped with a code for their status, with the same sentence and headers, and a request that does not validate is 422 `invalid_request` with its `errors`. The screens already read both shapes.
- Account, people and sign-in errors show the API's own sentence for a busy database (503) or a fault with its reference (500).

### Tests
- Every test starts with the database, stored originals, logs and staging folder inside its own temporary folder; `tests/test_isolation.py` fails if that stops holding.
- A deterministic fuzz suite for CSV, XLS, XLSX and PDF input (`backend/tests/fuzz`, included in `test-backend`).
- A browser smoke test (`npm run test:e2e` in `frontend/`): login, import and undo in a real browser against a scratch server.
- `app.tools.load_test` has distinct payee names, `--people`, `--series` and `--migration`, and times the waiting counts and link screens.

### Database
- 016: a row in a confirmed transfer is categorised Self transfer.
- 017: `import.hooks_done_at`.
- 018: `transaction_search`, an FTS5 trigram index on narration and note, kept by triggers.
- 019: index `transaction_amount_date`.

### Earlier work (October to early November 2026)
- Statement import with a balance check against the running balance, for HDFC, Indian Bank, SBI, Union Bank and Bank of Baroda, with one YAML profile per bank.
- Payees, people and UPI IDs: merges with Undo, name suggestions with a score and reasons, and link-rows saves with Undo.
- Transfer suggestions between your own accounts with evidence, Possible misses, and recurring-payment series with a monthly calendar. Nothing is applied until you confirm it.
- Categories from `backend/categories.yaml`, with hand-set choices never overwritten.
- Dashboard totals by month and year, backup, CSV and JSON export, and `app.tools.measure` to judge the suggestions on a copy of the database.
