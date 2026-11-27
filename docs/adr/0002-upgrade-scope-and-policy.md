# 2. The rules, jobs and AI upgrade: scope and policy

Status: accepted by the owner (2026-11-23).

## Context
FinTrack is a beta, single-user, local app. The owner wants it to automate categorisation and background work (a
rules engine and a jobs engine) and then to use free-tier AI to propose and explain, while deterministic code
validates and executes. Three standing rules do not allow that as written: no new dependencies, one network call
(ADR 1), and "measure before changing an algorithm". The roadmap is `plan/` (local) and, once split, `docs/upgrades/`.

## Decision
For this upgrade only:

- **Dependencies**: a new library is allowed when it is named in the roadmap's library table with a reason, or when
  the owner approves it at a design gate. Each use is recorded in the module README. Already approved in principle:
  `hypothesis` (dev), `httpx` (runtime, promoted from dev), `google-genai` (behind our own provider interface).
  Not adopted: Celery, Dramatiq, Huey, procrastinate, LangGraph, pydantic-ai. APScheduler is evaluated for
  scheduling only and adopted only if the criteria in the jobs design are met.
- **Network**: loopback only stays true for the app's own server. A second outbound path, to an AI provider, is
  allowed only through one gateway (`gateway.call`), with `ai_mode=off` by default, a model allowlist, local
  zero-spend budgets, and no fallback to a paid model. API keys come from environment variables only.
- **Real data**: nothing from the real database goes to a provider unless the owner has seen the exact redacted
  payload and approved it (single request or a scoped, expiring grant). `synthetic` mode works only on a database
  marked synthetic. Raw statements and narrations are never sent.
- **Database**: migrations 001-019 are never edited. The upgrade adds numbered, additive migrations (020 onward). No
  column rewrites on `transaction`. Cutovers that carry migration risk sit behind feature flags (`rules_engine`,
  `jobs_after_import`) and are removed after a soak the owner chooses.
- **Tests and CI**: synthetic data only. CI and the default test run need no API key and no network; an autouse
  fixture blocks sockets. Live-provider tests are opt-in and never run in CI.
- **Process**: tests first, one commit per step, module README and CHANGELOG in the same commit, pyright on changed
  files. Design gates D1 (rules), D2 (jobs) and D3 (AI) need the owner's approval before implementation starts.

## Consequences
- The README's "one network call" becomes "one network call, plus an optional, off-by-default AI provider call" once
  the gateway ships, described where the setting lives.
- The dependency rule in CLAUDE.md is relaxed for named libraries only; any other library still needs approval.
- Zero spend cannot be proven from the client: the budgets and allowlist are best-effort, and the owner must use a
  provider key from a project without billing enabled.
- A free-tier provider may use submitted data to improve its products, so real data stays opt-in per request.
- Tests that must reach no network need the socket-block fixture; adding a provider means adding a replay cassette,
  scanned for keys and non-synthetic data.

## Numbering note
`docs/` is listed in `.gitignore`, so ADRs are local files today and ADR 1 is not tracked either. This ADR takes
number 2, not 1 as the plan said. The later ADRs follow: 3 rules model, 4 jobs semantics, 5 AI gateway and privacy,
6 deterministic tools versus model explanations.
