# backend/app/api

The HTTP layer: FastAPI routers that read the request, call a function in `services/`, and shape the reply.
They hold no business rules and write no SQL. Each router is a module with a `router` object; `main.py` includes
them.

## Structure
| Module | Purpose |
|---|---|
| `deps.py` | `Conn` (one connection per request, closed afterwards) and `require_session` (the session guard) |
| `auth.py` | Password setup (needs the setup code printed at start: `403` without it), login, logout, password change; the only router without the guard. It also holds the recovery-code routes under `/api/settings/recovery`, which are guarded, and `POST /api/auth/recovery/use`, which is open because it is for someone who cannot log in |
| `settings.py` | The session limits (idle and absolute) the Settings page reads and saves, and `GET /api/settings/password`, when the password was last set or changed (`app_auth.changed_at`; never the password or its hash). Not under `/api/auth`, because the UI reads a 401 there as a wrong password |
| `imports.py` | Upload and preview a statement (direct or as a background job), page the held rows, commit (answers once the rows are in, with `steps: running`; payees and suggestions are made in the background and `GET /api/imports/{id}/steps` says `running`, `done` or `failed`, which runs again at the next start) |
| `history.py` | Import history, coverage, the stored original file, undo, deleting the stored original |
| `accounts.py` | Accounts and the holder-name suggestion; each account carries `statements` (the first and last date its active, dated imports cover, `balance_check` over all of them: `pass`, `fail`, `accepted` or `not_run`, and `behind`: its last statement ends over 14 days before the newest of any account; null when it has none) |
| `transactions.py` | `POST /{id}/category/automatic` gives a hand-chosen category back to the rules (a row not chosen by hand is returned as it is); listing (a row in a suggested or confirmed transfer carries its link, status and `transfer_score` (a row that has no person says `person_suggested` when its popup would suggest one: the same rule as `GET /api/people/row-suggestions/{id}`, asked for the whole page at once); each row also says who set its person (`person_source`: manual or link), and a page says what every matching row comes to (`amount_paise`, debits and credits alike, not only the page's)), edits, similar rows (`GET .../similar?include_manual=true` also lists the rows set by hand; `POST .../similar/apply` takes `hand_set_ids` for the ones the user ticks, and answers with what each changed row held before; `POST /api/transactions/similar/undo` puts them back, skipping any changed since), rows a manual transfer link could pair |
| `transfers.py` | Suggested, confirmed and rejected links (each leg names its account's bank and last four digits, and the listing says when transfers were last searched for, `last_checked`, kept in `app_setting` and moved by every matcher run); the matcher run; manual links; the possible-misses list (each pair has a `score` from the amount, the days apart and the channel, with nothing for evidence, so it stays under 65) and its yes/no answers (`POST /api/transfers/possible-misses/answer/undo` takes a no back; a yes is undone by unlinking); the payees offered as "is this you?" (`GET /api/transfers/own-payees`, `POST /api/transfers/own-payees/answer` with `payee_id`; a yes marks the payee as yours and returns the `save_id` to undo at `/api/people/links/{id}/undo`, a no is kept and answers with the `alias_ids` it covers, which `POST /api/transfers/own-payees/answer/undo` takes back) |
| `recurring.py`, `people.py`, `parties.py` | Recurring series (`GET /api/recurring` takes `limit` (1 to 500, default 500) and `offset`, works out only the series on the page, and says `total`: 18,401 series took 139 s and 1.2 GB, a page of 500 takes about 4 s; `POST /api/recurring/find` runs the detector now and says how many suggestions it added, kept and removed; it never confirms; each lists `expected`: its last payment and each expected one after it as paid, due, missed, upcoming or no_statement, the last when no statement covers every day the payment could have fallen on; `missed` still counts every payment that did not come); each also has a `score` of 0 to 100 and the `reasons` it adds up from, worked out from the series alone (payments seen 3 each up to 10, regularity up to 25, the same amount 25, a fixed day of the month 20), null and empty for a dismissed one; `invest` says most of its rows are in an investment category (a SIP); persons, the rows of chosen payees to tick (`GET /api/people/link-rows`), the people whose name a row carries, for its popup (`GET /api/people/row-suggestions/{id}`; suggests only) (each with a `score` of 0 to 100 and the `reasons` it adds up from, the strongest first: the person's own name 50, the same name on rows given to them 10 and 4 a row up to five, other rows of the payee given to them 5 each up to four), name suggestions for a person (`GET /api/people/{id}/name-suggestions`: rows nobody has and whose person was not chosen, whose cleaned name equals the person's name or a name on their rows; lists only, newest first, paged),  saving a link and its Undo (`POST /api/people/links`, `/links/{id}/undo`; `GET /api/people/recent` lists the links and merges not yet undone, newest first, each with the id its Undo takes), marking a payee as yours (`POST /api/people/mine`, undone the same way; `GET /api/people/mine` lists the marked payees with their save and date; the payee leaves `GET /api/parties` until then, and its rows read "You"); parties (`GET /api/parties?q=` keeps those whose name, UPI IDs or row narrations contain every word, in any case; up to 200 characters; every party also carries `linked`, the people some of its rows were given to with the row count, most rows first), payees of one known business made apart (`GET /api/parties/same-business`: each with the payee it would merge into, a `score` 0 to 100 and its `reasons` as points and text, nothing merged), payees of one kind whose names fit (`GET /api/parties/similar-names`: each pair with a `level` (1 the same name after cleaning, 2 reordered, initials or a typo) the payee it would merge into, a `score` and `reasons` the same way, nothing merged; a pair already offered as one business or kept apart is left out; `GET /api/parties/offers/checked` says when Find matches was last pressed and `POST` notes it now, changing no offer), merging (`GET /api/parties/{id}/merge-preview?into=` counts the recurring payments before and after; `POST /api/parties/{id}/merge` answers with a `merge_id`, and with 409 `series_clash` when both have the same recurring payment until `accept_shared_series`) "Keep apart" (`POST /api/parties/{id}/keep-apart` with `other`, 404 `not_apart` and `DELETE /api/parties/{id}/keep-apart/{other}` to take it back; the pair is not offered again, a merge by hand stays possible) and its Undo (`POST /api/parties/merges/{id}/undo`, which lists in `kept` what changed since and stayed with the target) |
| `categories.py`, `reports.py`, `backup.py` | Rules reload and re-run (the answer's `unknown_key` counts hand-set rows whose category is no longer in the file); period totals (`/summary` and `/monthly`, each of one account's rows when `account_id` is given, a missing one refused as `no_account`; `/summary`, whose money put in is also given by payee, and whose lines each say how much of them is a suggested transfer that waits: `pending_count`, `pending_paise`, counted in the line; `unknown_category` lists, by key, the rows whose category is not in `categories.yaml`, which are in no total) and the same totals for each month of a range (`/monthly`, up to two years; each month equals the summary of the same days); CSV, zip and JSON export; `POST /api/backup/zip/sealed` (the zip locked with a passphrase from the body, 422 `bad_passphrase` under 12 characters) |
| `rules.py` | `/api/rules`: the active ruleset, whether the rows are on it, the run in flight and every ruleset kept (`GET`); one ruleset with its content (`GET /{id}`); a draft copied from the active ruleset or from `from_id` (`POST /drafts`, 201), replaced whole with the revision that was read (`PUT /{id}`, 409 `stale_ruleset` for an older one, 422 `invalid_ruleset` naming the first problem and where) or discarded (`DELETE`); `POST /{id}/activate` (new rows follow it; stored rows do not move; `unknown_key_rows` counts rows whose category it lacks); `POST /{id}/dry-run` (what the draft would change, with the most common moves; nothing is written to the rows); `POST /apply` with `dry_run_id`, `POST /runs/{id}/undo` (`reactivate`, default true) and `POST /runs/{id}/resume`, which run in the request and answer `applied`, `skipped_manual`, `stale` and `new_rows` (an undo's `stale` is its conflicts, listed by `GET /runs/{id}/conflicts`), and are 409 `apply_not_enabled` unless `FINTRACK_RULES_APPLY=on`; `POST /runs/{id}/cancel`; `GET /runs` and `/runs/{id}` (its `error` is the kind of failure only) and `GET /runs/{id}/changes` (keys, sources and the deciding rule, paged by `after`, up to 1,000). Statuses: `not_found` 404; `not_a_draft`, `draft_exists` (a draft is already open), `stale_ruleset`, `in_use`, `no_active_ruleset`, `run_busy`, `bad_run_state`, `preview_stale`, `ruleset_changed`, `already_undone`, `undo_unfinished` and `apply_not_enabled` 409; `preview_expired` and `log_pruned` 410; `invalid_ruleset` 422; `run_failed` 500 (the run is kept, failed, and can be resumed or undone). A test holds the status table to the service's codes |
| `waiting.py` | `GET /api/waiting`: how many recurring series and transfers are suggested and not yet confirmed, for the sidebar; `people` is the payees offered for a merge, by business or by name, and not kept apart |
| `ui.py` | The built Angular app, served from the same port |

## Key flows
- **Guard.** `main.py` includes every router except `auth` and `ui` with `require_session`, so a route is behind
  login unless it is `/api/health` or an auth route. A test walks the routes to check this.
- **Errors.** A service raises its own `*Error`. The router turns it into an `HTTPException`. Where the UI must
  react, `detail` is `{"code", "message"}` with the status picked from a `_STATUS` table (`imports`, `history`,
  `transactions`, `transfers`) or from the exception's `status` (`parties`, `recurring`). Every other
  `HTTPException` (`auth`, `accounts`, `categories`, `settings`, an unknown path) may still carry a plain string:
  the handler in `main.py` wraps it as `{"code", "message"}` with a code for its status (`bad_request`,
  `unauthorized`, `forbidden`, `not_found`, `method_not_allowed`, `conflict`, `too_many_attempts`, ...), keeps the
  sentence and the headers (Retry-After on a lockout). A router that wants its own code passes a dict, as the
  routers above do. So a client can always read `detail.code` and `detail.message`.
- **Validation errors.** `main.py` replaces FastAPI's 422 body so the request body, which can hold a password, is
  not echoed back: `{"code": "invalid_request", "message", "errors": [{loc, msg, type}]}`. Page offsets are bounded (`deps.MAX_OFFSET`); any other number too large for SQLite (an id in a
  path, query or body) raises `OverflowError`, which `main.py` answers with 422 `out_of_range`.
- **Unexpected errors.** `main.py` answers an unhandled exception with 500 `internal_error` and a `request_id`; the
  traceback is in the log under that id and nothing about the fault goes to the client.
- **Database busy.** A write that cannot get the lock within `DB_BUSY_SECONDS` is 503 `database_busy` with `Retry-After`,
  not a 500; any other `sqlite3.OperationalError` is the usual 500 with a reference.
- **One process.** `main.py`'s startup takes `process_lock` on `<database>-lock` before it builds or migrates the database; a
  second process (`--workers 2`, a second copy of the app) stops with a message instead of answering 410 to previews the first
  one holds. Held previews, jobs and the loaded rules are per-process by design.
- **Static UI.** `ui.py` has a catch-all route and is included last. An unknown `/api/...` path is a 404, a
  missing file with an extension is a 404, and any other path returns `index.html` for Angular's router.

## Gotchas
- **No logic here.** A rule that two routers need belongs in a service.
- **Session cookie.** It has no `Max-Age`, so the browser drops it on close; the server ends a session on its
  own limits. It is `HttpOnly; SameSite=Strict; Path=/api`. With `FINTRACK_COOKIE_SECURE=1` (the app served over https)
  it is also `Secure`, named `__Host-fintrack_session` and `Path=/`, which a browser holds to those rules; the name and
  attributes come from `deps.cookie_name()` and `auth._cookie_attrs()`, so login, logout and the guard agree. A failed password change returns 403, because a 401 would send the UI to the login screen. So does
  a wrong password when turning the recovery code on, and that route is under `/api/settings`, not `/api/auth`, for
  the same reason.
- **Request size.** `body_limit.py` (pure ASGI) refuses a body past its limit with 413 before any route reads it: by
  `Content-Length`, and by counting the bytes of a body that declares none. The limit is `MAX_UPLOAD_BYTES` plus 1 MB of
  multipart framing on `/api/imports/preview` (`file_too_large`) and `MAX_BODY_BYTES` (1 MB) elsewhere (`body_too_large`).
- **Field limits.** Names, notes, keys, passwords and lists have a `max_length`: at most `deps.MAX_IDS` (10,000) row ids in
  one link save, apply or undo, 100 payees on the link screen, 100 characters for an account name or bank. A person or
  payee name allows 1,000 here and 100 in the service, so a name of 101 to 1,000 keeps the service's own message.
- **Upload.** FastAPI reads a declared form body before it runs dependencies, so `imports.preview_file()` declares no
  form fields and reads `request.form()` itself, after the session check: a client without a session costs nothing.
  It reads one byte past `MAX_UPLOAD_BYTES` and refuses the file; exactly one file is accepted per request. The read
  runs in a child process; `until_done_or_gone` polls `request.is_disconnected()` while it runs and, when the client has
  gone, sets the `cancel` event, which kills the child. A read that finds `PARSE_MAX_CONCURRENT` children alive is `busy` (429).
- **Hooks are installed by `app.main`.** It calls `services.hooks.install()` when it loads; importing a router or a service registers no after-import step.
- **Headers.** `security_headers.py` (pure ASGI, outermost, so a refused host or a 413 has them too) adds `nosniff`,
  `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY` and a Content-Security-Policy to every answer, and
  `Cache-Control: no-store` to `/api`; a header a route sets itself is kept. `/api` answers carry `default-src 'none'`.
  The page's policy (`ui.py`) is own-origin only; the build's one inline script is allowed by its sha256, read from
  `index.html` again when a new build replaces it, and `style-src` keeps `'unsafe-inline'` for Angular's component
  styles. There is no HSTS: a browser would pin `localhost` to https for every port.
- **Health.** `GET /api/health` opens the database, runs `SELECT 1` and compares `user_version` with the latest
  migration: `{"status": "ok", "schema": N, "version": "0.1.0"}`, or 503 `{"status": "unavailable"}` with the fault in the log only.
- **Interactive docs** (`/api/docs`, `/api/openapi.json`) are served only when `FINTRACK_DEBUG=1`; otherwise 404.

## Statement storage

Authenticated `GET /api/settings/storage` returns `{used_bytes, limit_bytes, files}`.
`DELETE /api/settings/storage?confirm=true` deletes originals only and returns `{files_removed, failed_files}`; missing confirmation is 400. Partial file failures return their count so the UI can offer a retry. Import commit returns 409 with code `upload_quota_exceeded` at the quota.
