# backend/app/repo

All SQL lives here, so another database could replace SQLite by changing only this package. Repo functions
take a connection and return dataclasses or plain values. They hold no business rules and never import
`services/` or `api/`. The schema is `backend/schema.sql`; changes after it are `backend/migrations/NNN_*.sql`.

## Structure
| Module | Purpose |
|---|---|
| `db.py` | The one place a connection is opened: `connect()`, `transaction()`, migrations, value checks (`require_paise`, `utc_now`) |
| `moves.py` | Data moves that run with a migration, in its transaction (`AFTER[7]`: the person field) |
| `transactions.py` | Writing an import and its rows (deduplicated per account); filtered reads; category, note and party edits; the rows of chosen payees for the link screen (`link_rows`); the narrations of a person's rows and the rows nobody has been given that contain a word (`narrations_of_person`, `unassigned_rows_containing`, `person_narrations_containing`) |
| `imports.py` | Import history, undo, and the opening and closing figures coverage is built from |
| `transfers.py` | Transfer links: the rows a matcher may pair, writing links, deciding them. `matchable_rows` reads only the free rows the matcher can use (a partner of the same amount in another account within 3 days, a sweep debit, and with one cash account the ATM and cash-deposit rows) through the `transaction_amount_date` index, so an import does not read a whole history; `free_rows` still reads them all |
| `recurring.py` | Rows a detector may read, writing suggested series, deciding series |
| `links.py` | The log of saves on the link screen (rows set, previous person, undone), who owns a UPI ID (`owned_vpas` lists an owner's, which is how the transfer matcher reads the user's own), and whether a payee is marked as yours (`party_stats` leaves such a payee out of a listing) |
| `parties.py` | Parties (self, people, merchants, institutions) and their aliases; merging |
| `accounts.py` | Accounts, the holder-name suggestion, balance snapshots |
| `reports.py` | Read-only sums for the dashboard: a period's rows (all, or one account's) by category, side and link state, the same by month, money put in by payee, and the rows that are a leg of a suggested transfer (the part of each group that waits) |
| `jobs.py` | The job queue's SQL (tables from migration 021: `job`, `job_event`): `enqueue` (one job per idempotency key while it waits or runs), `claim` (one statement under the write lock, so a job is never given twice; highest priority, then earliest due, then oldest), the worker's writes (`check_lease`, `heartbeat`, `save_checkpoint`, `succeed`, `fail`, `release`, `acknowledge_cancel`), each fenced by the lease token the claim gave and raising `LeaseLost` once the job was taken over, and what is done from outside (`cancel`, `retry`, `reap` for expired leases, `recover` for jobs a previous start left running). Every change of state is one guarded UPDATE with a `job_event` row in the same transaction. No clock and no policy: callers pass `now` (`stamp()`, one fixed form so times compare as text) and decide lease length and retry times. The queue is not exported, and Erase all data clears it `prune(finished_before)` deletes finished jobs older than a time. |
| `schedules.py` | The `schedule` table (migration 022): work that repeats. `add` (by unique name; one that exists is returned unchanged), `due` (enabled, past `next_run_at`, of the given kinds of job), `advance` (compare-and-set of `next_run_at`: only the tick that read the current slot moves it), `mark_ran`, `has_unfinished_job` (keys `schedule:<id>:<slot>`), `set_enabled`. The maths of slots and catch-up is in `services/schedules.py`; the table is not part of the JSON export |
| `auth.py` | The one password row and login sessions (hashes only). The row also has six `recovery_*` columns for the optional recovery code: all NULL while it is off, all set while it is on |
| `settings.py` | `app_setting`: numbers the person sets on the Settings page; a missing key means the default in `app.config` |
| `rules.py` | Rulesets and rule runs (migration 020): a ruleset is a snapshot of categories and rules stored from and read back into the pure `app.rules.RuleSet`; `create_draft`, `replace_draft` (by revision), `activate`, `load`, `delete_ruleset`, `find_by_checksum`, `rows_outside_categories`; and runs: `create_run`, `transition`, `record_chunk` (change log, cursor and counts in one transaction), `changes`. Nothing in the app calls it yet |
| `erase.py` | Erase all data: every row of every table, the `self` party put back, freed pages zeroed and the file compacted |
| `measure.py` | Read-only counts for `app.tools.measure` (numbers only, never names, amounts or narrations; the screen-only reports `upi_id_counts`, `payee_names` and `vocabulary_rows` are the exception, reduced by the tool) |
| `backup.py` | Everything read for the CSV, full backup and JSON export; the load into an empty database |

## Key flows
- **Opening the database.** `connect()` builds a new file from `schema.sql`, then applies each migration
  above its `user_version`. A file with tables but no version, or a newer version than the app knows, is
  refused and left untouched. Foreign keys are on and the journal is WAL. Before a pending migration runs on
  an existing database, `connect()` copies it to `backups/<name>.before-v<N>.<date>_<time>.db` beside the file
  (SQLite's backup API), keeping the newest 3 per database; if the copy fails the migration does not run.
  A migration with a data move in `moves.py` runs it after the file in the same transaction, so a failed move
  leaves the old version. Migration 007 gives a row a payee (`party_id`) and a person (`person_id`) apart:
  the move puts each person you chose by hand in `person_id` and finds the payee again from the narration.
  Migration 008 adds `party.entity_key` (unique when set), the key of the known business a payee stands for.
  Migration 009 adds `clue_owner` (who owns a UPI ID: a person, or you), `link_save` (one entry per save on the
  link screen, with when it was undone) and `link_save_row` (each row a save gave a person, and the person it had).
  Migration 010 adds `clue_owner_prev` (the owner a UPI ID had before a later save took it over, so that save's Undo can give it back).
  Migration 011 adds `party.merged_into_id` (a merged payee is kept and points at the one it joined), `party_merge` (one
  entry per merge, with when it was undone) and `party_merge_item` (the clues, rows, owners and series it moved).
  Migration 012 adds `recurring_series.dropped_into_id`: a series a merge folded into another is kept, hidden, with the
  one it joined, so Undo can bring it back. `recurring.list_series`, `get_series` and `save_suggestions` skip a folded
  series, and `save_suggestions` never deletes a series another was folded into.
  Migration 015 adds `transfer_check`, which nothing uses: the "last searched" stamp is `app_setting` `transfers_checked_at`
  (epoch seconds). The file stays because a database that already ran it is newer than the app otherwise, and `connect()`
  refuses to open that. A migration is never removed once it has run anywhere.
  Migration 014 adds `party_apart`: a pair of payees the user kept apart (lower id first, one row per pair, dropped with
  either payee), read by `parties.apart_pairs` so the pair is not offered for a merge again.
  Migration 013 rebuilds `review_label` so an answer is either about a pair of rows or about a UPI ID (`alias_id`),
  never both; the answers already there are copied with their ids.
  Migration 016 gives a row in a confirmed transfer the category Self transfer (a rule category other than Fund
  transfers, and anything set by hand, stays); the rules and the Transfers page keep it so from then on.
  Migration 017 adds `import.hooks_done_at`: NULL while the steps after an import (payees, transfer suggestions,
  recurring, people) have not finished, so the app runs them at its next start. Earlier imports count as finished.
  Migration 018 adds `transaction_search`, an FTS5 trigram index on narration and note (external content, so no
  second copy of the text; triggers keep it current). See "Text search" below.
  Migration 019 adds the index `transaction_amount_date` (amount, date) that `transfers.matchable_rows` reads through.
  `parties.move_party` writes those entries and `parties.mark_merged` hides the source; `restore_moved` and
  `finish_merge` undo it; `get_party`, `parties_by_id`,
  `party_stats`, `list_people` and the name lookups skip a merged party, and `resolve` follows the pointer.
- **Transactions.** The connection is in autocommit. `transaction(conn)` is all-or-nothing and becomes a
  savepoint when one is already open, so a service can make several repo calls one unit. Never write `BEGIN`
  by hand. The outermost one is `BEGIN IMMEDIATE`: it takes the write lock at once and waits for it up to
  `config.DB_BUSY_SECONDS` (10 s, also the connection's busy timeout). A deferred `BEGIN` that reads first and writes later
  can find the database changed under it and fail with `SQLITE_BUSY_SNAPSHOT` without waiting. A wait that runs out is
  `database is locked`, which `main.py` answers with 503 `database_busy`. A reader does not wait (WAL).
- **Text search.** `transactions._where` turns each word of `q=` into a candidate set: the FTS match on narration and
  note, plus rows whose payee or person name contains the word (names stay in `party`, so a rename or merge does not
  rewrite an index). A word shorter than three characters has no trigram and is not narrowed. The candidate set only
  narrows the scan: the `LIKE` test still decides every row, so a match is the same with or without the index (FTS
  folds Unicode case, `LIKE` is ASCII-only, which is why the index must not decide). When a word has more than 4,096
  candidates, `query_transactions` drops the narrowing for it and scans by date, which is faster for a broad match.
  The count and the sum of a list page are one query. `narration_contains` narrows through the same index.
  `backup.EXPORT_TABLES` names application tables only, so the index and its shadow tables are never exported; a
  load into a new database fills the index through the triggers.
- **Importing.** `insert_import()` records the import and its rows in one transaction. A row's identity is
  its dedupe key, with an occurrence counter, so a repeated payment is kept and a re-import maps onto the same
  keys. `import_transaction` says which imports carry which rows.
- **Undo.** `undo_import()` deletes the rows only that import carries and the transfer links on them, keeps rows
  another import also carries, and removes its snapshots. The import record and its stored file stay. It must
  run inside a transaction. The caller checks `own_confirmed_links()` first and decides whether a confirmed
  link may go.

## Data dependencies
Tables: `party`, `party_alias`, `account`, `import`, `transaction`, `import_transaction`, `transfer_link`,
`recurring_series`, `recurring_series_txn`, `account_snapshot`, `review_label`, `link_save`, `clue_owner`, `link_save_row`, `clue_owner_prev`, `party_merge`, `party_merge_item`, `party_apart`, `transfer_check` (unused), `app_auth`,
`session`, `app_setting`, `ruleset`, `ruleset_category`, `ruleset_rule`, `rule_run`, `rule_run_change`; the virtual table `transaction_search` (migration 018) is derived from `transaction`.
`review_label` holds the user's yes/no answers on what the app asked about (an answer key for measuring): on a pair of
rows, one per pair and kind, which goes with its rows when an import is undone (`transfers.labelled_pairs`,
`label_count`); or on a UPI ID (`alias_id`, kind `own_vpa`), one per ID and kind, which goes with the alias and so
outlives the rows it was seen on (`transfers.alias_answers`, `set_alias_answer`). A 'mine' `link_save` with no
`payee_id` is the user's yes on an ID; no payee is hidden by it. `backup.EXPORT_TABLES` lists those the JSON export
carries, each after the tables it points to; the password and sessions are left out.

## Rulesets and runs (`rules.py`)
- A ruleset is immutable once active: only a draft is replaced (whole, with the revision the caller read, or `StaleRuleset`) or discarded. The repo is
  the only guard, there is no trigger, so write a snapshot only through it. `activate` reads the snapshot back, validates it, compares its checksum
  with the one written with it, retires the active ruleset and activates the draft in one transaction; any failure changes nothing. Versions count up
  from the highest one kept. `parent_version` has no foreign key, because a parent may be pruned.
- A ruleset a run points at cannot be deleted (`InUse`), nor can the active one, so a change log can always name its rule.
- A run is `pending` then `running`, then `completed`, `failed` or `cancelled`; a failed or cancelled run goes back to `running` to resume; a completed
  apply becomes `undone` or `partially_undone`. An apply or undo holds `active_slot` while pending or running, and a unique index lets only one hold
  it (`RunBusy`); a dry run does not. The slot, the state and the times are changed only by `transition`, and the table checks they agree.
- `record_chunk` writes a chunk's change log, the cursor and the counts in one transaction, only to a running run, and never moves the cursor back. A
  crash between chunks leaves the log equal to the work that was committed.
- `rule_run_change` holds a dry run's proposals and an apply's or undo's changes: the key and source before and after, the rule that decided it (none
  for the refund and confirmed-transfer behaviours of the engine) and `via`. A manual row never appears in it. It goes with its row, its run, and can
  be pruned alone (`delete_changes`).
- `reactivate` puts a retired ruleset back as the active one (the snapshot is untouched). A failed or cancelled apply may also become `undone` or `partially_undone`, so what an interrupted apply did can be reversed. `unfinished_runs` lists what a restart left pending or running, `undo_runs_of` an apply's undos, `unmatched_changes` the rows in one log and not another (an undo's conflicts), `delete_run` removes a preview and its proposals (an apply that followed it keeps it), `make_aggregate_only` turns a running preview into counts only.
- `transactions.transactions_after` walks rows by id from a cursor, `move_rule_categories` writes rule results only where a row still holds the (key, source) the caller read (a manual row never matches, and no move may name the manual source), and `count_after` counts rows added since.
- The five tables are in `backup.EXPORT_TABLES` (a restored database keeps its rulesets, runs and logs) and are emptied by erase. `app_setting` is not
  exported, so a restored database has no `ruleset_applied_id` or engine flag, and may hold a run that was `running` when the file was written.
- The foreign keys from a rule or the refund category to its snapshot's categories are deferred, so a snapshot is written in any order and checked
  at commit. `transaction()` now rolls back if the commit itself is refused.

## Gotchas
- **Manual choices win.** Category and party carry a `*_source`; bulk writes refuse to change a row set by
  hand (`StaleRows`), and rule runs skip those rows.
- **Nothing here confirms anything.** Transfer links and recurring series are written as suggestions; the
  caller says which status to set.
- **Portability.** Only INTEGER and TEXT columns; money is integer paise, dates are ISO text. Integer columns
  carry `CHECK (typeof(x) = 'integer')` because SQLite would otherwise store `12.5` silently. Use
  `ON CONFLICT DO NOTHING`, not `INSERT OR IGNORE`.
- **Quote `"transaction"` and `"import"`:** they are SQL keywords.
- **Timestamps** have no database default; the repo writes `utc_now()` (ISO 8601, UTC).
- **Variable limit.** Queries over many ids go in chunks of 500, well under SQLite's limit.
- **Perf.** The first and last row of each import are found with `MIN`/`MAX` in one pass, not window functions,
  which took seconds at 500,000 rows.
- **Migrations** are named `NNN_name.sql`, numbered without a gap, and hold no `BEGIN` or `COMMIT`: `connect()`
  wraps each file and its `user_version` in one transaction. Never edit one that has shipped.

`imports.mark_files_deleted` records deletion timestamps for supplied hashes in batches of 500 inside one transaction. It preserves earlier deletion timestamps and changes no transactions or accounts. No schema migration is needed for bulk original-file deletion.
