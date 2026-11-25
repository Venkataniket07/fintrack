# backend/app/services

Business rules over `repo/` and the core modules. A service opens no HTTP concerns and writes no SQL; the
routers in `api/` call it, and it calls `repo/`. Several repo writes that must succeed together are wrapped in
`repo.db.transaction()` here.

## Structure
| Module | Purpose |
|---|---|
| `preview.py` | Parse one file (in a child process, `app/isolated.py`), run the checks, match an account. Writes nothing; holds the parsed rows under a token. A read that is too slow, too big, cancelled or refused for `busy` is a `PreviewError` with its own code |
| `preview_jobs.py` | Reads a long PDF in a background thread; the caller polls for progress |
| `imports.py` | `commit()` a held preview in one transaction; runs the post-import hooks, or leaves them to the caller with `defer_steps` |
| `after_import.py` | The steps after an import, in the background: `commit()` for the API (imports, then queues the steps and answers `running`), by default one worker thread that runs them one import at a time on its own connection, or, with the `jobs_after_import` flag set to `jobs` (`jobs_mode.py`, `python -m app.tools.jobs_mode after_import jobs`, or `FINTRACK_JOBS_AFTER_IMPORT`), a job `import.after` with the key `import.after:<id>`: each step is one chunk (its own transaction with the lease check, its name saved as the checkpoint), so a retry after a wait runs only the steps that did not finish, every step is still tried when an earlier one failed, the import is marked finished in a last transaction, and a job for an import that was undone meanwhile does nothing. `resume_pending()` at startup runs `finish_pending` (thread) or adds a job per unfinished import (jobs), and `steps()` answers the status route from either (a waiting or running job is `running`; its retry wait too). `INLINE` still runs the steps in the request in tests. The same flag moves the steps after an undo (`after_undo()`, called by `undo.undo`): a job `import.undo_hooks` with the key `import.undo_hooks:<id>` runs `POST_UNDO_HOOKS` as chunks with the same checkpoint and retry; in `thread` mode they run in the request, and an exception from one is not caught |
| `hooks.py` | `install()` sets `imports.POST_IMPORT_HOOKS` and `POST_UNDO_HOOKS`: the one list that says which steps run after an import or an undo, and in what order |
| `undo.py` | Undo an import: its rows, unless another import carries them, and its snapshots |
| `history.py` | Import history, statement coverage, the stored original files |
| `counterparties.py` | Finds or makes the party each row's money went to, by alias; one payee per known business |
| `links.py` | Saving a link (ticked rows get a person, their UPI IDs get an owner, taking over one another person owned; yours are never taken) and its Undo; marking a payee as yours (its UPI IDs and rows become yours and it leaves the payee list, undone by the same Undo); `marked_mine` lists the payees marked as yours with the save that undoes each; `own_vpa` makes one UPI ID yours without hiding its payee; after an import, new rows whose UPI ID has a person as owner get that person (never by account number or name) |
| `parties.py`, `people.py` | Renaming and merging parties; the persons a row can be given (`rows_with_person_suggestion` asks the row-suggestion rule for a page of rows at once: the rows given to people are read once for the page and each narration's cleaned name is parsed once, kept in a cache; a 100-row page took 15 s with 13,346 rows given, now 0.5 s); the rows of chosen payees to tick for a person; `person_suggestions_for_row`: the same rule seen from one row (the people whose name it carries; nothing for a row that has a person or whose person was chosen); `name_suggestions`: rows nobody has whose cleaned name equals the person's name or a name on their rows (nothing looser; never a hand-set row; it lists and links nothing) |
| `transfers.py` | Runs the transfer matcher, which reads as the user's own the names and UPI IDs on their own party and the UPI IDs they own in the clue-owner list (a yes, a payee marked as yours), never an ID a person owns; the user's confirm, reject, unlink, restore and manual links; `near_misses` lists pairs that meet every rule but have no evidence; `missed_sample` picks the (at most 50, same-day only) the user is asked about; `answer_missed`: yes links the pair by hand, no hides it until `undo_missed_no` takes it back (a yes is for good: unlink it from Confirmed; `NotAnswered`, `NotANo`); `own_payee_offers` lists the payees on confirmed two-sided transfers, most transfers first, leaving out the user, persons, payees already marked as yours, and any payee with a UPI ID the user said no to or a person owns; `answer_own_payee`: yes marks the payee as yours (`links.mark_mine`, undone by its save), no keeps every UPI ID of the payee as not yours so the payee is not offered again, even for an ID it gains later, and returns those IDs (`alias_ids`); `undo_own_payee_no` removes the no on the IDs it is given and the payee is offered again; `own_vpa_offers` / `answer_own_vpa` are the same question per UPI ID and no route calls them now |
| `recurring.py` | Runs the detector; the user's confirm and dismiss; due dates, missed payments, drift; the state of each expected payment against the account's statement coverage (a payment no statement covers is "no statement", never "missed"); which "missed" series no statement can confirm; bills that change amount and are in no series |
| `transactions.py` | Listing, category/note/person edits, `automatic_category` (a category the user chose goes back to what the rules say now, as a rules run would give it, including Self transfer on a confirmed leg), rows that look like one |
| `active_rules.py` | The one place that says which rules are in force: the active stored ruleset. `current(conn)` is an `Active`: its `categories` (key, label, kind, `exclude_from_spend`, refund category: what reports and filters read) and `classify` / `confirmed_transfer_category`, compiled once per checksum (a few are kept; one indexed read of the active row per call, so an activation, an undo or another database needs no invalidation). A database with no active ruleset (a new one, one restored from a backup that had none, one just erased) is given the shipped default first (`rules_seed.ensure_seeded`); a default file that cannot be used stops that with its line and changes nothing. Imports, rows given back to the rules, confirmed transfers, reports, the kind filter, recurring, the CSV and the category list all ask it; nothing else reads `categories.yaml` at run time. An import reads the narrations before the write lock and classifies inside the transaction, once the account id is known, because a rule may read the account (about 40 µs a row) |
| `categories.py` | Giving stored rows a category by the rules in force: `back_to_rules` (a row the user set goes back to what the rules say), and the rows of a confirmed transfer get the Self transfer category and have it taken back when the transfer is unlinked (see below). Re-running the rules over every row is a preview and an apply on the Rules page (`rules_apply`) |
| `rules_seed.py` | `import_categories(conn, path=None)`: `categories.yaml` (or the file the `rules_import` tool names) as a stored ruleset, in one transaction; `ensure_seeded(conn)` stores the shipped default as the active ruleset when none is active. The first import (or one when nothing is active) makes it the active ruleset; a file with different rules while another is active becomes a draft that names the active one as its parent; a file whose rules a stored ruleset already has (checked by the ruleset's checksum, so formatting and comments do not count) is a no-op. `activate=True` makes a changed file's rules (or a draft stored earlier) the active ruleset instead. A bad file is refused with its line (`RulesSeedError`, code `bad_file`; `not_translatable` for a valid file the rules language cannot hold, such as a category with over 200 keywords). It reads the rows only to count those whose category is not in the rules; none is changed. The `rules_import` tool calls it |
| `rules.py` | Rulesets as the owner works with them, raising `RuleError` with a `code`: `new_draft` (a copy of the active ruleset, or of a retired one to go back to it; one draft is open at a time, so a second is refused as `draft_exists`: it would be copied from rules that may since have been replaced, and activating it would drop what the first brought in), `edit_draft` (whole replacement, with the revision read; its previews go with the old content), `discard_draft`, `activate` (refused while an apply or undo is in flight; says how many stored rows have a category the rules lack), `status` (active ruleset, `applied_id`, `in_sync`, the run in flight, `CODES` lists the codes `RuleError` can carry), `get`, `list_rulesets`, `run`, `runs` and `changes` (reads for the API; a missing run is `not_found`) and `parse` (JSON to a `RuleSet`, naming the first problem). `applied_id` is `app_setting.ruleset_applied_id`, the ruleset the rows were last brought to; a database that was only imported has none, so `in_sync` is false until an apply or undo has finished |
| `jobs.py` | The worker runtime for the job queue (`repo/jobs.py`). A handler is a function of a `Context`, registered by kind with `@register`; it does its work in `ctx.chunk(checkpoint)` blocks, each of which commits its writes, the new checkpoint and a lease check in one transaction (a worker that lost its lease commits nothing), and calls `ctx.check()` between them, which renews the lease and raises `Cancelled`, `Stopped` (the app is closing) or `LeaseLost`. Delivery is at least once, so a handler must be safe to run again; a retry starts from `ctx.checkpoint`. `Runtime.run_one` claims a due job of a kind that has a handler and maps the outcome: returned -> succeeded; `Cancelled` -> cancelled; `Stopped` -> handed back with the attempt refunded; `PermanentError` -> dead; `RetryableError` or any other exception -> back to the queue at the time the retry policy gives (the default, `backoff`: 5 s doubling with each attempt, capped at 5 minutes, jittered down by up to half; none after `max_attempts`), else dead; the failure is stored as the exception's class name, never its text. Time comes from a `Clock` (`ManualClock` in tests). `start()` makes `JOB_WORKERS` threads (`config.py`; none when no handler is registered, so the app is unchanged until something registers one), `enqueue()` adds a job and wakes a waiting worker, and `stop(grace)` lets a running handler end at its next `ctx.check()`. A worker that dies keeps its job on paper: worker 0 reaps jobs whose lease ran out every `JOB_REAP_SECONDS` (`reap`), and `start()` first takes back every job a previous start left running, whatever its lease says (`recover`, by the start's id in the owner name); each counts as an attempt, so a job that keeps killing the process is dead after `max_attempts`. `cancel(conn, id)` and `retry(conn, id)` are what the API calls (through `jobs_view.py`). The app starts the workers after startup and stops them before releasing the process lock |
| `schedules.py` | Work that repeats. A schedule's slots are `next_run_at + k * step` (an interval, or a day at `daily_at`, UTC). `tick()` takes each due schedule of a kind that has a handler and, in one transaction, moves `next_run_at` past the slots that have come (compare-and-set) and adds the jobs its catch-up policy asks for under the key `schedule:<id>:<slot>`; if adding fails everything rolls back and the slot is tried at the next tick. After downtime `skip` runs the latest slot only if it is under `JOB_SCHEDULE_GRACE_SECONDS` old, `run_once` (default) runs one job for all missed slots, `run_bounded` the latest `catch_up_limit`. A schedule whose last job is still waiting or running adds none, so runs do not pile up. The slots are worked out, not looped over. `DEFAULTS` are the app's own schedules, made the first time a runtime with a handler for the kind ticks (one that exists is never changed). A worker ticks every `JOB_SCHEDULE_SECONDS` and `start()` ticks once, which is where a downtime is caught up |
| `jobs_view.py` | The queue as the Jobs page reads it. `overview` (counts of every state, the newest jobs, whether workers run here), `detail` (a job and its history in words), `cancel`, `retry` and the schedules with `set_schedule_enabled`. A job's title is made from what its payload points at (a rules job: the version applied or undone; the steps after an import: the import's id) and its progress from the run it walks (rows checked out of the preview's rows; an undo against the rows the apply changed) or from the steps its checkpoint lists; a kind it does not know is shown by its type. A rules job is not retryable here: the run it walks is no longer running after a failure or a cancel, so a job put back would do nothing, and the run is resumed on the Rules page. Refusals are `JobError` with a `code` |
| `jobs_maintenance.py` | The app's housekeeping jobs; importing it registers them. `jobs.prune` (daily at 03:30 UTC) deletes finished jobs and their events older than `JOB_HISTORY_DAYS` (30) |
| `rules_apply.py` | Moving the stored rows onto a ruleset. `dry_run(draft)` evaluates it over every row and stores the proposals (key and source before and after, the deciding rule) for 30 minutes, or counts only above 50,000 proposals (`aggregate_only`; that cap is a first guess, not measured). `apply(preview)` checks the preview is finished, unexpired, of an unchanged draft (checksum and revision) and made against the ruleset that is still active, then in one transaction takes the run slot, activates the draft and starts; it walks rows by id up to the preview's last row, `rules_apply_chunk` rows (default 1,000) per transaction that reads, evaluates, writes, logs and moves the cursor together. A row is written only if it still holds what the preview saw and the rules still say what it said: otherwise it is `stale`; a row set by hand is counted in `skipped_manual` and never written (also refused in SQL); rows added after the preview are `new_rows` and left to the rules they were imported under. An aggregate-only preview is evaluated once more first and refused when the count drifted. `resume` carries on a failed or cancelled run from its cursor (an apply only while its ruleset is still active), `cancel` stops one between chunks, a chunk that meets a busy database is tried 3 times, and any other failure marks the run `failed` with the kind of error only. `undo(apply)` reverses its log where the row still holds what the apply gave it, as its own chunked, resumable run; the rest are conflicts (`conflicts(undo)` lists them) and leave the apply `partially_undone`; it puts the previous ruleset back at the end unless something else has been active since (`reactivate=False` to leave it). Logs are kept for the newest 20 applies and undos (`prune_logs`, run when a run finishes), so an older apply is refused as `log_pruned`. `recover` runs at startup and marks a run left pending or running `failed`, keeping its cursor. Facts take the payee from the narration; the resolved payee is not used yet. The API is `/api/rules`. With the `jobs_rules_apply` flag at `jobs` (`python -m app.tools.jobs_mode rules_apply jobs`; default `request`, which is the behaviour above) `apply`, `resume` and `undo` only start the run (the draft is activated and the run made, as before) and add a job `rules.run` with the key `rules.run:<run id>`, and the outcome they return is the run as it stands, still `running`; the job walks the same chunks, checking the job between them and taking its transactions under the lease check. The run's own state and cursor stay the record of where it is: a shutdown hands the job back and the next start carries on from the cursor, a cancel of the run or of the job stops it between chunks (the run is left cancelled, resumable), a failure marks the run failed and ends the job dead without a retry (the person resumes it, which adds a new job), and `recover` leaves a run alone while a job holds it. The Rules, Preview and History pages show a run's progress while a job walks it (`run-progress`), and the Jobs page lists the job |
| `waiting.py` | Counts the suggestions that wait for a decision (suggested recurring series, suggested transfers); counts only, nothing is applied |
| `erase.py` | Erase all data: checks the password, empties the tables (`repo/erase.py`), then removes stored statements, before-migration copies and staging, and opens a new setup code (the typed `erase` is checked in the UI) |
| `accounts.py`, `reports.py`, `backup.py`, `auth.py` | Accounts (and what their statements say together: dates covered, balance check, behind; a failed check the user has not accepted wins, then one not run, then accepted breaks); the period summary (its money put in is also grouped by payee) and `monthly()`, the same totals for each month of a range, sharing the summary's rule for which total a row is in (each line of the summary also says how much of it is the legs of a suggested transfer that still waits, counted in the line); CSV, zip and JSON export and load; the password and sessions |

## Key flows
- **Import.** `preview_file()` (or `preview_jobs` for a long PDF) returns a `Preview` and holds the parsed rows
  in memory under a random token. `imports.commit()` stores exactly those rows, so what is saved is what the
  user saw. It stores the file, writes the import, rows, snapshots and account in one transaction, then runs
  `POST_IMPORT_HOOKS`.
- **Hooks.** `hooks.install()` (called when `app.main` loads, and by the load-test tool) fills `imports.POST_IMPORT_HOOKS`
  with counterparty resolution, the person link (`links`), the transfer matcher and the recurring detector, in that order,
  and `POST_UNDO_HOOKS` with the matcher and the detector. Importing a service module registers nothing, so a tool must call
  `install()` to run the steps. The counterparty step has to be first, because a series needs each row's party and a UPI ID
  is found through its payee's alias; no other step reads another's result. A hook that fails is logged and never hides the import that triggered it (the
  post-undo hooks are not wrapped: an exception from one does not reverse the undo). Each post-import hook returns
  whether it finished; when all did, `run_hooks` sets `import.hooks_done_at`, and `commit()` says whether they all did (`CommitResult.steps`: `done` or `failed`; `running` when the caller deferred them). The API defers them to `after_import`: the queue is in memory, the state is `hooks_done_at`, and a step that failed or a restart leaves the import for the next start. At startup `finish_pending` runs the hooks again
  for each active import where it is NULL (a crash between commit and hooks, or a hook that failed), so they must be safe to run twice.
  The matcher hook reads `matchable_rows`, not every free row: on a scratch 100,000-row history a 300-row import's matcher step
  went from 17 s (8 s for 1,500 rows) to under 1 s, mostly the cost of reading and parsing rows that had no partner.
  It reads the same rows the full scan would have used, and `test_matcher_narrowing` holds the two to the same links.
  A stored file whose import never reached the database (a crash between the two) is still left on disk.
- **Undo.** `undo()` removes the rows only that import carries and their transfer links. A confirmed transfer
  link refuses the undo unless the caller passes `unlink_transfers`. Rows the user edited by hand (category, note or
  person) and rejected transfer pairs refuse it too (`hand_edits`) unless the caller passes `confirm_edits`;
  `undo_preview()` returns those counts without changing anything.

## Gotchas
- **Errors.** Each module raises its own `*Error` subclasses. Where the UI must react, the exception has a
  `code` that the router maps to an HTTP status. The message is shown to the user, so write it for them and
  keep library text and file content out of it.
- **Held previews live in memory.** They expire after `PREVIEW_TTL_SECONDS`, are capped by count and by total
  memory, estimated as each one's file plus `PREVIEW_ROW_BYTES` per parsed row (`app.config`), and are gone after a restart. Each preview and job belongs to the session that made it
  (its token hash): only that session can read or commit it, another session's token is refused like an unknown
  one, and a logout forgets only its own. A password change forgets those of every session it ends (all but the one that changed it). The PDF password is used for the parse and never kept, on the preview
  or on a job. A token buys one commit: `commit()` claims it (`preview.claim`) so a second commit of it, even at the same
  moment, is refused like an expired one; a refusal or a failed write releases it so the user can choose again; a commit
  that wrote discards it. The post-import hooks run after that, so a failing hook cannot make a retry double the rows.
- **Session times.** `auth.status` counts as activity and, for a live session, returns the seconds left before
  the idle limit and before the 12-hour limit. Both are read from the stored session, the values that really
  end it, plus the idle limit itself, which a tab needs to time itself after each request. Login and setup
  answer with all three at full. A logged-out status has none of them.
- **Session limits are saved, not fixed.** `auth.limits` reads the idle and absolute limits from `app_setting`
  and falls back to the defaults in `app.config`. `auth.set_limits` accepts 2 to 60 minutes idle and 1 to 24
  hours absolute, and gives every open session its absolute end again from when it began, so a change applies
  to logins already open: a shorter limit ends an older login at its next request, a longer one lengthens it.
- **Download staging.** A backup or export is built in a private folder under `config.STAGING_DIR` (`staging/` at the project
  root, git-ignored), not the shared temp folder, and sent from there; the route removes it afterwards. At startup, with the
  process lock held, `sweep_staging` empties the folder, so a crash mid-download leaves nothing behind.
- **Sealed backup and erase.** `write_sealed_backup` builds the plain zip in the staging folder, seals it with the passphrase
  (`backup_crypt`) and removes the plain one; the passphrase is in the request body and is never stored. `erase.erase_all` needs the
  password again (a wrong one counts toward the login wait), empties every table in one transaction with `secure_delete` on, compacts
  the file (`VACUUM`, WAL truncated), removes the stored statements, this database's before-migration copies and the staging
  folder, drops held previews, and makes a new setup code. Backups and exports the user saved are theirs and stay.
- **Setup code.** `open_setup` runs at startup: with no password set it makes a one-time code (80 bits, held in memory), which
  `announce_setup` prints to stderr and nowhere else. `setup` needs it (`BadSetupCode`, 403), compares it without regard to
  case or dashes, and forgets it once a password is set. `config.SETUP_CODE_REQUIRED` is not an environment setting; tests turn it off.
- **New passwords.** `_new_hash` takes 12 to 256 characters and refuses a weak one (`password_strength.weak`: a short list of
  well-known choices, fewer than 5 different characters, or a hit in the filter of leaked passwords) with a message that does not say why. When those pass, `breach_online.seen` asks Have I Been Pwned (prefix only; see `app/breach_online.py`), and a hit is refused with the count ("appeared 4,821 times in known data breaches"). No answer is not a refusal. It runs for setup, a change,
  a recovery-code reset and the reset tool. A password set under the old 8-character rule still logs in; only a new one is checked.
- **Login lockout.** `_attempt` counts the attempt as a failure, and sets the wait, in one transaction before the password is
  checked, and clears the count if it was right; the slow scrypt check runs outside that transaction. Guesses that arrive
  together queue for the write lock and each sees the others' count, so at most `LOGIN_FAILURES_BEFORE_WAIT` + 1 are ever
  checked (12 parallel guesses against a limit of 5 were all checked when the count came after the check).
- **Recovery code.** Off unless turned on. `auth.turn_on_recovery` checks the password (a wrong one counts towards
  the login lockout), makes 25 characters from a 32-character alphabet without I, O, 0 and 1 (125 bits), keeps
  only their scrypt hash with its own salt and costs, and returns the code once in five groups of five. Doing it
  again replaces the code; `turn_off_recovery` deletes the hash. A password change leaves the code as it is.
  `use_recovery(code, new)` is for someone who cannot log in: it reads the code as typed (case, dashes and spaces do
  not matter) and counts a wrong one in the same failure count and wait as a wrong password, so a code is no way
  round the lockout. A right code sets the new password, ends every session, and is used up, as one change; no
  session starts, the person logs in with the new password. The answer for a wrong code is the same when no code is
  turned on, and takes as long, so a guess cannot tell whether there is one. A bad new password costs no attempt.
- **Suggestions only.** The matcher and the detector write suggestions. A decision by the user is never
  overwritten, and a rules run skips rows categorised by hand.
- **A merge keeps the source, hidden.** It moves aliases, rows (as payee and as person), the UPI IDs the source owns
  and recurring series to the target, writes down each thing it moved (`party_merge`, `party_merge_item`) and sets
  `party.merged_into_id` on the source. Every list and lookup of parties skips a merged one, and a known-business key
  of a merged payee leads to the payee it joined (`parties.resolve`). A link save counts the unticked rows of the UPI IDs it would own by looking each up (up to 20 IDs) or, for more, in one pass over the rows (500 IDs took 70 s one by one, 4 s in a pass). Undoing a link save follows the same pointer, so
  a person merged since the save still gets its rows and UPI IDs taken back. A payee marked as yours is refused, as
  source or target, until the mark is undone.
  When both payees have the same recurring payment (account, direction, cadence, amount), `merge_preview` says how
  many recurring payments there are before and after, and the merge refuses (409 `series_clash`) until
  `accept_shared_series`; then the source's series is folded into the target's: its rows join that series, which keeps
  its own status, and it stays hidden (`recurring_series.dropped_into_id`) for the Undo.
  Undoing a merge shows the source again and moves back each recorded thing that is still with the target; one
  changed since (a row given to someone else, a UPI ID another save took over) stays and is listed, and one that no
  longer exists is left out. Merges unwind in order: while the target is itself merged, its merge is undone first. A
  person whose name another person now has does not come back until that one is renamed.
- **A known business is one payee.** A row that no payee owns by alias, and whose narration matches an entry of
  `backend/entities.yaml`, gets that business's payee (`party.entity_key`), made on the first such row. A UPI ID
  that a payee already owns stays with it, so payees made before the list are not merged; that is a suggestion for
  you to confirm, not something import does. A broken list is set aside and rows resolve by their own clues.
  `same_business_suggestions` is that suggestion: it judges each merchant or institution payee by its UPI IDs and
  names as a new row would be (`match_entity`), and offers every payee of a business that has several, each into one
  target: the business's own payee, else the one with most rows (the older on a tie). A payee that fits two
  businesses, a person and one marked as yours are left out. It writes nothing; the yes is the ordinary merge, with
  its preview and Undo. `keep_apart` stores the answer "not one business" (`party_apart`, migration 014) and the pair is no longer offered; a merge by hand is still allowed, and `undo_keep_apart` offers the pair again. `similar_name_suggestions` also offers pairs of one kind (people, shops, banks) whose names fit (`names.suggest_pairs`, level 1 and 2), each into the one with more rows (the older on a tie); a pair kept apart, and two payees of one known business (the offers above cover them, even where that pair was kept apart), are left out. `waiting.counts` counts both kinds of offer left as `people`: about 350 ms on 3,300 invented payees.
- **A person changes no total.** The category still says what a payment was for; the person says who.
- **Payee and person are two fields.** A row's payee (`party_id`) is who the narration names, found by the
  resolver and never set by hand; its person (`person_id`, `person_source` manual or link) is the user's.
  Setting a person leaves the payee, and so recurring series (grouped by payee), as they were. A payee that is
  itself a person (merged into one) gives its new rows that person as a link. A manual choice, even "nobody", is
  never replaced.
- **A confirmed transfer is Self transfer.** Confirming a link, making one by hand, and a rules run give both rows
  `self_transfer` (source `rule`), so the list and the Untagged filter agree with the popup. Only a row the rules left
  without a category or gave Fund transfers changes: a category chosen by hand, or a more specific rule such as Auto
  sweep, stays. Unlinking, and an undo that removes the link, hand the row back to the rules (the undo picks those rows in SQL, `repo.transfers.self_transfer_ids_outside_confirmed`, not by reading every row while it holds the write lock); a Self transfer the user
  chose stays. A file with no `self_transfer` category changes nothing. Migration 016 did the same for the rows already
  confirmed.
- **Totals.** Rows in a confirmed transfer or in a category marked `exclude_from_spend` are shown as excluded
  and are in no total. Investment is its own total and never counts as income or expense. A row whose category key is not
  in the categories in force (renamed or removed in the rules in use) is in no total either:
  `summary` lists it by key in `unknown_category` and `monthly` leaves it out, so it is never guessed to be spend or income.
  A reload keeps such a hand-set row as it is and counts it in `Recategorized.unknown_key`.
- **Similar rows and rows set by hand.** `similar` lists the rows with the same VPA (else cleaned name) whose
  category (or person) was not set by hand; with `include_manual` it lists the hand-set ones too, and the UI shows
  them apart, unticked. Applying names them apart (`hand_set_ids`), so an ordinary list can never change one: the
  ordinary ids must still be rows not set by hand, the hand-set ids rows still set by hand, or the whole request is
  refused (`rows_changed`). A hand-set row changed this way is the user's choice and is `manual` again. The answer
  carries what every changed row held before (`previous`: value and source); `POST /api/transactions/similar/undo`
  puts a row back only while it still holds what was applied, by hand, so a later choice stays. It needs no table:
  the client holds the answer.
- **Row kinds.** `GET /api/transactions?kind=` keeps spend, income, invest or transfer by the same rules as the
  totals above, so the four kinds together hold every row once. `review` is the rows that still need a decision:
  no category, a flag, or only a suggested transfer, and no confirmed one.
- **One payee.** `GET /api/transactions?party_id=` keeps the rows whose payee is that party (not the person set on
  the row); it combines with every other filter. `involving_id=` keeps the rows that name a party as payee or as
  person (a row with both is listed once), which is what that party's row count adds up; the merge review lists a
  person's rows with it.
- **Text search.** `GET /api/transactions?q=` keeps the rows where every word typed is in the payee name, the
  person name, the note or the narration, in any case; `%` and `_` are plain characters. Words may match in
  different fields. The trigram index in `repo/` only narrows which rows are tested, so the result is the same as a
  plain substring test; a word of fewer than three characters is tested row by row.

## Retained originals

Import commit reports `upload_quota_exceeded` without consuming its preview or changing database rows.
`history.delete_files` deletes stored originals and orphans while retaining transactions, accounts and import history. Successful or already-missing hashes get deletion metadata in batches; failed file removals remain retryable and are counted in the result. A database failure after file removal is repairable by retrying.
Storage operations and backup snapshots share `storage.access()`. Original-file downloads use a private staging copy so deletion cannot break a response; response cleanup or the startup sweep removes the copy.
