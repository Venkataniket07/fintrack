# Phase 2: jobs engine (design, gate D2)

Status: approved by the owner at D2 (2026-11-24), with APScheduler not adopted. Build 2.1 to 2.5 first, then stop for review before 2.6. Changes since this was written: `recategorize` no longer exists (the reload was removed in 1.9), so the handlers are `import.after`, `rules.apply` (with undo and resume) and the post-undo hooks; applying through the queue changes the Rules page from a result to progress, which is decided at 2.6; the `schedule` table comes with 2.4 as migration 022, since a migration is never edited. Decisions J1-J6.

## 6. Phase 2: Jobs Engine (own SQLite queue)

### J1. State machine
1. **Design**: states `queued`, `running`, `succeeded`, `cancelled`, `dead`. Retry wait is `queued` with a future `run_after`. Transitions (each is an UPDATE guarded by the expected state, and for worker actions also by the lease token): enqueue -> queued; claim: queued -> running (attempts+1); success: running -> succeeded; retryable failure: running -> queued with backoff while attempts < max, else dead; permanent failure: running -> dead; cancel: queued -> cancelled immediately, running -> sets `cancel_requested` and the handler moves it to cancelled at its next checkpoint; lease expiry: running -> queued or dead (reaper); manual retry: dead or cancelled -> queued with attempts reset; graceful shutdown release: running -> queued with the attempt refunded. Terminal: succeeded, cancelled, dead. Every transition writes a `job_event` row.
2. **Alternatives**: a separate `failed` and `retry_wait` state (more states for no behavioural gain); event sourcing only (heavier).
3. **Trade-offs**: few states keep the claim query simple; history lives in `job_event` instead of in the state name.
4. **Failure scenarios**: illegal transition attempted (guard matches 0 rows, treated as a no-op and logged); a terminal job re-queued by mistake (only the manual retry path can do it).
5. **Tests**: hypothesis state-machine test that random sequences of actions never reach an illegal state; every transition recorded in `job_event`.
6. **Approval**: with D2.

### J2. Atomic claim and lease fencing
1. **Design**: claim is a single statement in `BEGIN IMMEDIATE`: `UPDATE job SET state='running', lease_owner=?, lease_token=lease_token+1, lease_expires_at=?, attempts=attempts+1 WHERE id=(SELECT id FROM job WHERE state='queued' AND run_after<=? ORDER BY priority DESC, run_after, id LIMIT 1) RETURNING *`. The lease token is the fencing token. Heartbeats, checkpoints, completion, failure and all business writes made by a handler run through `ctx.transaction()`, which in the same SQLite transaction first checks `UPDATE job SET heartbeat_at=? WHERE id=? AND lease_token=?` and aborts with `LeaseLost` if it matches no row. A worker that was suspended (laptop sleep) and lost its lease therefore cannot commit effects. Time comes from an injectable clock.
2. **Alternatives**: advisory in-memory locks (lost on crash); fencing only on job-row writes (does not protect business effects); no leases, rely on `process_lock` (wrong after a suspended thread resumes).
3. **Trade-offs**: every chunk carries one extra guarded write; it is cheap in WAL and is the price of correct takeover.
4. **Failure scenarios**: two workers race (single-writer SQLite serialises claims, one wins); lease expires while the handler is mid-chunk (its next guarded write fails, chunk rolls back); clock jump (fencing, not time, is what protects effects).
5. **Tests**: N threads claim M jobs, no job claimed twice (repeat many times); zombie worker's commit rejected after takeover; heartbeat extends lease; expired lease reaped; injectable clock jumps.
6. **Approval**: with D2.

### J3. At-least-once with idempotent effects
1. **Design**: delivery is at-least-once, never promised exactly-once. A handler must be safe to run again: effect and checkpoint commit together; set-based or `INSERT OR IGNORE` effects; `UNIQUE` natural keys. Enqueue is idempotent through `idempotency_key`, unique among non-terminal jobs (partial index). Handler contract documented. A generic test runs every registered handler twice, and with a crash after each chunk, and asserts equal final DB state.
2. **Alternatives**: exactly-once via a job-effect ledger (heavy, mostly unnecessary here); no contract (silent double effects).
3. **Trade-offs**: handler authors carry the idempotency burden; the shared test makes it enforceable.
4. **Failure scenarios**: crash after the effect but before the ack (re-run, no double effect); duplicate enqueue by a double click (second returns the existing job); a handler with a non-idempotent step (caught by the double-run test).
5. **Tests**: double-run and crash-after-chunk for `import.after`, `rules.run`; enqueue idempotency under concurrency.
6. **Approval**: with D2.

### J4. Checkpoints consistent with completed work
1. **Design**: a checkpoint is written only through `ctx.chunk()`, which commits the chunk's effects, the checkpoint JSON and the lease check in one transaction. There is no checkpoint write outside that path. For `import.after`, each of the four steps (counterparties, links, transfers, recurring) is one chunk, and `hooks_done_at` is set in the final chunk's transaction. A retry resumes after the last committed chunk.
2. **Alternatives**: checkpoint after the chunk in a second transaction (a crash between them repeats or skips work); checkpoint only on success (no resume).
3. **Trade-offs**: a step must fit one transaction (already true today); long steps hold the writer lock as they do now.
4. **Failure scenarios**: crash between steps (resume at next step); step fails midway (its transaction rolls back, retry reruns that step only).
5. **Tests**: crash injection at each chunk boundary and inside each step; resume end state equals uninterrupted end state; `/steps` response unchanged at every point.
6. **Approval**: with D2.

### J5. Cancellation, retries, shutdown and recovery
1. **Design**: cancellation is cooperative: handlers call `ctx.check()` between chunks; committed chunks are kept (handlers may define compensation, for example rules apply stays resumable or undoable). Retries: handlers raise `RetryableError`, `PermanentError`, or anything else (treated as retryable until `max_attempts`, default 3). Backoff is base 5 s x 2^n with jitter, capped at 5 minutes. Attempts are counted at claim, so a job that kills the process cannot loop forever. Shutdown: lifespan sets a stop event, workers finish the current chunk within a grace period, then release the lease and refund the attempt. Startup recovery: because `process_lock` guarantees one process per database, every `running` job whose lease owner has a different boot id is requeued at startup before workers start. The lease reaper covers the rest.
2. **Alternatives**: hard thread kill (unsafe); retry forever (poison jobs); recover only through lease expiry (slow restarts).
3. **Trade-offs**: cooperative cancel is not instant for long chunks; chunk size bounds the delay.
4. **Failure scenarios**: process killed mid-chunk (chunk rolled back by SQLite, job requeued on next start); handler ignores cancel (finishes, state `succeeded`, documented); database busy (retryable, backoff).
5. **Tests**: cancel queued and running; retry schedule with the injectable clock; poison job reaches `dead`; graceful shutdown refunds the attempt; subprocess kill test and restart finishes the job; startup recovery with stale boot id.
6. **Approval**: with D2.

### J6. Scheduler and catch-up; APScheduler evaluation
1. **Design**: `schedule(id, job_type, interval_seconds | daily_at, next_run_at, catch_up, enabled)`. A tick enqueues due schedules and advances `next_run_at` in one transaction, with idempotency key `schedule:{id}:{slot}`, so it neither double-fires nor loses a slot. Catch-up policies: `skip` (drop missed slots), `run_once` (default: coalesce all missed slots into one run now), `run_bounded` (at most K). After downtime (the app only runs while you run it), overdue schedules are handled once at startup under their policy, and `next_run_at` moves to the next future slot aligned to the interval. Initial schedules: recurring detection, missed-recurring check, pruning of change logs and old job history.
   **APScheduler evaluation (scheduling only)**: adopt only if one of these holds: cron expressions are required, or calendar and timezone-aware triggers are required, or misfire handling becomes more complex than the table logic. If adopted, use the stable 3.x line (check the current release status of 4.x before deciding), a memory job store, and a callback that only calls `enqueue(type, key)`; persistence and catch-up remain ours. Recommended for v1: do not adopt; interval and daily-at are about 80 lines.
2. **Alternatives**: APScheduler with a persistent store (second source of truth, duplicate state); OS Task Scheduler (app may not be running, harder to test); cron-only library.
3. **Trade-offs**: own ticker means we maintain the trigger maths; it avoids a dependency whose job store and misfire logic we would not use.
4. **Failure scenarios**: laptop asleep over several slots (run_once coalesces); clock set back (slot key prevents duplicates); schedule handler enqueue fails (transaction rolls back, slot retried next tick).
5. **Tests**: slot computation with injectable clock; catch-up per policy; no double-fire under concurrent ticks; restart after downtime.
6. **Approval**: you approve the APScheduler verdict at D2.

### Phase 2 steps and acceptance
2.1 job table, state machine, claim and fencing (repo-level tests only). 2.2 worker runtime and lifecycle. 2.3 retries, cancel, reaper, startup recovery. 2.4 scheduler. 2.5 port `import.after` behind `jobs_after_import` (`/steps` contract unchanged, `INLINE` test switch kept). 2.6 port `rules.apply` (`rules.run`) and post-undo hooks. 2.7 API `/api/jobs` (list, detail, retry, cancel, schedules) and `pages/jobs/` (mockup approval). 2.8 remove the legacy thread (approval).
Acceptance: killed process finishes its work after restart; double-run test passes for every handler; existing import tests pass unchanged; Jobs page shows history and retry.
Validation: `.\tasks.ps1 test-backend repo`, `api`; concurrency and crash tests repeated 50 times; scratch server killed mid-import, then restarted.
Rollback: until 2.8 the flag `jobs_after_import=thread`; after it, only the earlier build (migrations 021 and 022 are additive). `jobs_rules_apply` stays a flag.
