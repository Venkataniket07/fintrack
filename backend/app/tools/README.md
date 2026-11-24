# backend/app/tools

Command-line tools for the person running FinTrack, started with `python -m app.tools.<name>` from `backend/`
(the root README shows each with its options). They call the same `repo/` and `services/` code as the app, and
none of them starts the server.

## Structure
| Tool | Purpose |
|---|---|
| `load_export.py` | Fill an empty database from the JSON export (`GET /api/backup/export.json`) |
| `open_backup.py` | Open a sealed backup (`.ftbackup`) into its zip; asks for the passphrase, never overwrites |
| `build_password_filter.py` | Build `backend/data/weak_passwords.bloom` from a plain password list you downloaded; prints counts only and makes no network call; the filter is the offline backup of the online check (`app/breach_online.py`) |
| `reset_password.py` | Set a new app password when the old one is forgotten |
| `resolve_parties.py` | Give rows imported before counterparty resolution their party; `--dry-run` rolls back |
| `repair_cut_upi_ids.py` | Split payees the old parser joined through a cut UPI ID (`2@axl`); resolves those rows again by the whole ID; `--dry-run` rolls back. Back the database up first |
| `rules_import.py` | Store `categories.yaml` as the database's ruleset (`services/rules_seed.py`): the first run makes it the active ruleset, a rerun with the same rules changes nothing, changed rules while another ruleset is active become a draft, or the active ruleset with `--activate`; `--file` takes another categories file, `--dry-run` rolls back. Prints counts only, including the stored rows whose category the rules do not have; no row is changed |
| `reload_categories.py` | Categorise every row again from `categories.yaml`, as `POST /api/categories/reload` does, from the command line; `--file PATH` reads another file. Hand-set categories are kept. In shadow mode it prints the `rules shadow:` comparison line (counts and category keys only). A bad file or the `db` engine is refused and nothing changes. The app reads the file when it starts, so restart it after changing the file |
| `rules_mode.py` | Show or save which engine categorises: `legacy`, `shadow` (see `services/rules_shadow.py`) or `db` (the active stored ruleset decides and `categories.yaml` is not read; refused with no ruleset). Prints only the mode |
| `review.py` | Parse one statement and write an HTML report to compare with the original; `--export-golden` writes a golden file |
| `reimport.py` | Load every statement in a folder into a scratch database to check a parser change |
| `measure.py` | Counts from a copy of the database (read-only) to judge the suggestions before and after a change; `pairs` counts the payees that may be one, per kind, and the time to compare them; `entities` lists the most frequent UPI IDs; `categories --rules FILE` runs a proposed categories file over the rows without writing and counts the rows per category and the Spends per month, before and after; `vocabulary [--min-rows N] [--min-share F]` lists words that could be new keywords (see Gotchas) |
| `load_test.py` | Time the screens' reads on a large synthetic database (about 15 minutes at the default 500,000 rows); `--people` and `--series` shape it, `--migration FILE` times a draft migration on a copy |

## Gotchas
- **Counts only.** The tools that read real statements or a real database print aggregates, never file names,
  narrations or amounts.
- **Which database.** `load_export`, `reset_password`, `resolve_parties`, `reload_categories`, `rules_import`, `rules_mode` and `repair_cut_upi_ids` use the app's own database
  (`FINTRACK_DB_URL`) unless `--db` is given. `reset_password`, `resolve_parties`, `reload_categories`, `rules_import`, `rules_mode` and `repair_cut_upi_ids` report a missing database
  instead of creating one; `load_export` creates it and loads only into an empty one, all or nothing.
- **`measure` never writes to the database.** It needs `--db` (no default, so it cannot hit the live file by
  mistake), opens it with `repo.db.open_read_only` and refuses a schema older than the app's. `save()` accepts
  numbers only, so a name or narration cannot reach the printed or saved report. The exception is
  `measure entities`: it lists UPI IDs with their row counts, so it never calls `save()`, ignores `--out`, and
  counts phone-number IDs (10 digits before "@") without listing them. It also prints the rows each term of
  `entities.yaml` catches (counts keyed by the file's own terms).
- **`measure vocabulary` prints words.** Like `entities`, it never calls `save()` and ignores `--out`. It reads what the
  rules read (counterparty name and VPA handle on a rail, the cleaned text elsewhere; never a note), keeps words of 3
  or more letters and none with a digit, and leaves out rows whose payee is a person or the user. A word is a
  candidate for a category when adding it to that category's keywords puts at least `--min-rows` hand-set rows right
  with at least `--min-share` of the rows it changes right; it is chosen on the rows whose id does not end in 0, 1 or
  2 and scored again on those. Hand-set payees that are not a person (a tiffin stall named after its owner) still
  give names, so a word is a keyword only if it is a brand or bank wording; categories.yaml is committed.
- **Scratch databases.** `reimport` refuses an existing file and `load_test` builds in a new temporary folder
  (removed afterwards unless `--keep`). Neither touches the app's database or uploads.
- **Passwords** are never taken on the command line by `reset_password` (asked twice, not echoed), so they stay
  out of shell history.
- **`review` and `reimport`** write under `review/` and read `test-data/`; both are git-ignored. A statement that
  fails its balance check is still loaded by `reimport`, shown as "fail", which the import flow would block.
- **`load_test` uses invented data only.** Payee names are two letters-only words, because a digit is cleaned away and every payee would collapse into one name. Link and save times are the mean of the calls made. A migration's time is the best of three fresh copies, since copying varies with the disk; it includes the copy the app takes before migrating.
