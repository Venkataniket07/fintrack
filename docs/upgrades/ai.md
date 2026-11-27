# Phase 3: AI gateway and evaluation (design, gate D3)

Status: proposed, waiting for the owner's approval at D3. Decisions A1-A7.

## 7. Phase 3: AI gateway and evaluation harness

### A1. AI disabled by default
1. **Design**: `ai_mode` defaults to `off`. One choke point, `gateway.call()`, checks the mode, the provider flag and the policy before any provider object exists. Provider keys come from environment variables only, never the DB, logs or API responses. `synthetic` mode is allowed only when the active database is marked synthetic (`app_setting.db_is_synthetic`, set by the seed and load tools), so real data cannot leak under that mode.
2. **Alternatives**: UI-only toggle (bypassable by other code paths); a config file (easy to commit by mistake).
3. **Trade-offs**: one choke point makes direct provider calls a review failure.
4. **Failure scenarios**: missing or empty config (fail closed); mode flipped mid-request (checked at call time); a key in a log line (redaction filter plus a test).
5. **Tests**: mode `off` opens no socket (autouse socket-block fixture) and constructs no provider; synthetic mode refused on a non-synthetic DB; key never in logs, traces or responses.
6. **Approval**: with D3.

### A2. Zero-spend enforcement
1. **Design**: the client cannot verify the billing tier, so enforcement is layered and honest about its limit: (a) allowlist of free-tier model ids in a reviewed config file; (b) local per-minute and per-day budgets for calls and tokens, set below the published free limits with a margin, kept in `ai_usage`, reserved atomically before the call and reconciled from usage metadata after; (c) caps on input size, output tokens and tool-call steps; (d) no fallback to another model or provider; (e) a provider billing or quota error disables that provider until the next reset; (f) setup checklist: use a key from a project without billing enabled and confirm it in the provider console. Local counters are best-effort and cannot guarantee zero spend if the key's project has billing on.
2. **Alternatives**: trust provider limits only; ask the provider for remaining quota (not offered consistently).
3. **Trade-offs**: conservative budgets may stop you before the real limit; that is the intended direction of error.
4. **Failure scenarios**: counter lost on crash (reservation row survives; reconciled at startup, counted as used); model removed from the free tier (allowlist review at adoption and when the S3 spike runs); retry storms (retries consume budget).
5. **Tests**: budget exceeded refuses without calling; allowlist refuses unknown models; reservation and reconcile; no fallback after a failure; billing error disables the provider.
6. **Approval**: you review the allowlist and budget numbers at D3 against the provider terms checked on that date.

### A3. Explicit approval before real data leaves the machine
1. **Design**: a real-data request first becomes a stored `ai_outbound_request` (status `proposed`) with the exact redacted payload and its sha256. The UI shows the payload preview. You approve a single request, or grant a scoped, expiring approval (default 1 hour, server-side). The gateway sends only a payload whose hash matches the approved one, and refuses otherwise. All approvals and sends are recorded without payload content.
2. **Alternatives**: a global "allow AI" checkbox (too coarse); approval stored in the browser (forgeable, lost on reload).
3. **Trade-offs**: more clicks for real data; scoped grants soften that without a permanent opt-in.
4. **Failure scenarios**: payload changes after approval (hash mismatch, refused); approval expires mid-agent-run (the run pauses and asks again); two tabs approve the same request (idempotent).
5. **Tests**: send without approval refused; hash mismatch refused; expired grant refused; approval and send audit rows contain no payload text.
6. **Approval**: wording of the disclosure shown to you at D3; each first real-data use of a new feature needs your confirmation.

### A4. Privacy-safe payload preview
1. **Design**: a redaction pipeline classifies each field as drop (account numbers, VPAs, phone numbers, reference numbers, names the task does not need), pseudonymise (payees and people become `Payee_A`, stable within the request, mapped back locally), generalise (dates and amounts only to the precision the task needs) or keep. Aggregates are preferred over rows. Raw narrations are not sent in v1. The preview shows the destination provider and model, fields included and redacted, a token estimate, and the free-tier data-use warning. Answers are re-hydrated locally.
2. **Alternatives**: send rows and rely on provider privacy terms (rejected); local-only models (kept as an optional later provider).
3. **Trade-offs**: less context lowers answer quality for some questions; narration-level questions are out of scope for v1.
4. **Failure scenarios**: a field not covered by a rule (default is drop, allowlist-based, not blocklist); pseudonym collision (unique per request, tested); re-hydration leaking a name into logs (logs hold counts only).
5. **Tests**: allowlist-based redaction on synthetic records; a scan for account-number and VPA patterns in every outgoing payload in tests; pseudonym round trip; preview equals what the provider mock receives.
6. **Approval**: the field classification table at D3.

### A5. Provider error categories and retry policy
1. **Design**: `AiConfigError` (mode off, no key) and `AiPolicyError` (budget, allowlist, approval, hash) never retry. `AuthError` (401/403) never retries and disables the provider. `QuotaExhausted` (daily limit, billing) never retries and disables until reset. `RateLimited` (429) retries at most 2 times, honouring `Retry-After` only up to a cap, with jitter, each attempt counted against the budget. `Unavailable` (5xx, timeout, connection) retries at most 2 times with exponential backoff. `BadRequest` and `ContentBlocked` never retry. `MalformedOutput` gets one repair attempt that sends only the validation error, no data, then fails. No retry ever switches provider or model. Phase 2 maps these to `RetryableError` or `PermanentError`.
2. **Alternatives**: generic retry-on-any-error (spends budget on hopeless calls); fallback chain (violates zero-spend).
3. **Trade-offs**: stricter taxonomy needs per-provider error mapping code, tested with cassettes.
4. **Failure scenarios**: provider returns an unknown error shape (mapped to `Unavailable` once, then permanent); `Retry-After` of hours (not honoured, job fails and is rescheduled by the jobs engine instead).
5. **Tests**: one test per category with the mock provider injecting the failure; retries count against the budget; no fallback.
6. **Approval**: with D3.

### A6. Evaluation and CI without API keys
1. **Design**: all tests run against the mock and replay providers. Replay cassettes record our normalised request and response at the `Provider` interface, synthetic data only, and a test scans every cassette for key patterns and non-synthetic markers. An autouse fixture blocks sockets in the whole suite. Live tests carry the `live_ai` marker, need an env key and an explicit flag, and never run in CI. Scenario files (YAML) cover tool selection, rule generation, rejection of unauthorised writes, injection text inside narrations, malformed output, rate-limit and outage handling, number agreement with the SQL services and recovery after shutdown. A report compares models and prompt versions on the same scenarios. Prompts are versioned files and the version id is stored in every trace.
2. **Alternatives**: HTTP-level cassettes (tie tests to SDK internals); live tests in CI (needs keys, flaky, may spend).
3. **Trade-offs**: replay checks our code path, not the model's current behaviour; live runs by you cover that.
4. **Failure scenarios**: cassette goes stale after a prompt change (version mismatch fails the test with a clear message); a key pasted into a cassette (scan fails the build).
5. **Tests**: the harness has tests of its own (scenario loader, replay mismatch, report generation); CI step runs `python -m app.tools.eval_ai` on the mock.
6. **Approval**: none beyond D3.

### A7. Deterministic tools vs model-generated explanation
1. **Design**: tools return typed `ToolResult(facts, evidence_txn_ids, params, computed_at)` from existing services. The model's answer is structured: claims that reference figures by `tool_call_id.path`, and a renderer fills the numbers from tool results; the model never types a figure that the UI shows as fact. Any numeric token in free text that matches no tool result is flagged as unverified. If verification fails, the UI shows the deterministic table only and withholds the explanation. The UI labels two areas: "Computed by FinTrack" and "AI explanation". The contract is fixed in Phase 3 and used in Phases 4-6.
2. **Alternatives**: let the model write numbers and check afterwards (weaker); no explanation at all (loses the feature).
3. **Trade-offs**: placeholders constrain the model's wording; accuracy on figures is the priority.
4. **Failure scenarios**: model invents a figure (flagged, explanation withheld); tool returns partial data due to missing statement coverage (the `coverage` gaps travel in the result and the answer must mention them).
5. **Tests**: fabricated-figure detection; placeholder substitution; coverage gap propagated; numbers equal `reports.summary` for synthetic ledgers.
6. **Approval**: with D3.

### Phase 3 steps and acceptance
3.1 core types, errors, policy, budgets, `ai_usage` (migration 022, additive). 3.2 mock and replay providers plus eval harness, runnable in CI. 3.3 redaction, payload preview and approval store. 3.4 Gemini and Cloudflare adapters. 3.5 trace tables (`agent_run`, `agent_step`) and `app.agent` logging. 3.6 settings UI (mockup approval). 3.7 live smoke run by you with synthetic data.
Acceptance: mock-driven scenario passes end to end; CI green with no keys and no network; `ai_mode=off` opens no sockets; no key, prompt or payload in logs.
Validation: `.\tasks.ps1 test-backend` (all, with socket block), `python -m app.tools.eval_ai`, grep of `logs/fintrack.log` after the live run, `ai_usage` under the daily cap.
Rollback: `ai_mode=off` (default); migration 022 is additive.
