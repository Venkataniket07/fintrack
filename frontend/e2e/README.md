# Browser smoke test

From `frontend/`, run `npm run build` then `npm run test:e2e` using Node 24,
the installed backend requirements and Chrome, Chromium or Edge. No extra npm or Python dependency.
The `ui-checks` CI job is configured to run this against the production build on Ubuntu (not yet run there); local Windows runs use the repo virtualenv.

The runner starts its own loopback server on an OS-assigned port, with a new temporary
database, uploads, staging, logs and browser profile. It never connects to an existing
FinTrack instance. Only password setup is seeded through the test API; the browser must
log in, upload an invented two-row CSV, confirm the new-account import, and confirm undo.
Checks cover the login redirect, exact saved dates/amounts/directions, active/undone history,
retention of the original file, removal of transactions, reload persistence and browser errors.
Browser interactions use Chrome DevTools Protocol with Node's built-in WebSocket.

### Smoke test: where the two versions stand

The same smoke test also exists as a Playwright spec, `smoke.pw.ts` (`npm run test:smoke`). It has parity with
`smoke.mjs`: the same flow, the same exact values and data reads, on its own fresh scratch server and browser
profile, and it additionally fails on failed requests, HTTP errors and any request that leaves the scratch
server. Until a CI run has passed it, `smoke.mjs`, `npm run test:e2e` and the CI `browser` job stay as they
are. After the first green CI run of `ui-checks`, the cutover is: point `test:e2e` at `test:smoke`, remove the
`browser` job in the same commit, and delete `smoke.mjs`. If parity is ever lost, the boundary is CDP for the
smoke only and Playwright for everything else.

## Playwright specs (`npm run test:ui`)

`playwright.config.ts` runs `*.pw.ts` files in this folder with Chromium only, dark colour scheme,
reduced motion, `en-IN`, `Asia/Kolkata`, one worker and no parallelism (every spec shares one seeded
server). Vitest never sees them: they are not `*.spec.ts` and live outside `src/`. The Angular
`tsconfig`s do not include this folder and Playwright does not type-check, so the config is plain `.ts`.

- `global-setup.ts` starts `server.py` the way `smoke.mjs` does (new temp folder, repo `.venv` or
  `FINTRACK_E2E_PYTHON`, `FINTRACK_BREACH_CHECK=off`), runs `node e2e/seed.mjs <url> --self-check`
  (setup fails if that fails), logs in once and saves the cookie to `storage-state.json` in the temp folder.
  The address and that file reach the specs through `FINTRACK_E2E_BASE_URL` and
  `FINTRACK_E2E_STORAGE_STATE`. Teardown stops the server (whole process tree on Windows) and deletes
  the folder, also after a failed setup or a killed runner. Nothing is kept on failure; the server log is
  printed.
- The built UI is `FINTRACK_E2E_UI` (relative paths resolve from the working directory), default
  `dist/frontend/browser`. Setup prints the folder, warns that the default may be stale (run
  `npm run build` first) and fails if there is no `index.html`.
- Browser: `FINTRACK_E2E_BROWSER` (an executable, the same variable as the smoke test), else
  `FINTRACK_E2E_CHANNEL` (`chrome`, `msedge`), else Playwright's bundled Chromium, which CI downloads.
  Nothing here downloads a browser. Checked on Windows with Playwright 1.65.1: both an installed Chrome
  through `executablePath` and the `chrome` and `msedge` channels work with no download; the bundled
  Chromium is not installed on this machine, so the default fails to launch until it is.
- `fixtures.ts` is what specs import. Its `test` takes the address and the saved login from setup (a spec may
  override `storageState`; use `{ cookies: [], origins: [] }` for logged out) and fixes `Date` at
  2026-11-30 10:00 +05:30 with `context.clock.setFixedTime` (timers keep running), so the Dashboard shows
  November 2026. It also exports `appUrl(path)` and `openRoute(page, path)`, which waits for network idle and
  for the loading placeholders (`.skeleton`, "Loading…" status) to go.
- Projects: `harness` (`harness.pw.ts`, proves setup, login, clock and the login form), `layout`, `known-defects`,
  `a11y` and `smoke` (one file each, `layout.pw.ts` and so on). `visual` (`visual.pw.ts`) exists only on CI or with
  `FINTRACK_E2E_VISUAL=1`, and only when `e2e/__screenshots__/visual` exists or `FINTRACK_E2E_UPDATE=1`.
  Baselines go to `e2e/__screenshots__/{project}/{spec file}/{name}`.
- Reports and traces: `frontend/playwright-report` and `frontend/test-results` (git-ignored); traces on first retry.

## Visual specs

`visual.pw.ts` takes the 900px-high viewport of 12 screens at 390, 820 and 1440 (36 tests, `[X-1] <screen> @<width>`),
with the clock fixed, animations off and fonts awaited. Only text that depends on the server's own clock is masked
(Rules "since" date, History and Jobs times, Recurring states and their tallies, "Last checked", "Last changed"); no payee,
category, data date or other money figure is. `maxDiffPixelRatio` 0.002 and `threshold` 0.2 are set for the project in the
config. The Setup screen needs a server without a password, so its tests start a second scratch server with
`FINTRACK_E2E_NO_PASSWORD=1` (read by `server.py`).

Baselines come from CI only (font rendering differs between machines). To check determinism locally, set
`FINTRACK_E2E_VISUAL=1`, `FINTRACK_E2E_UPDATE=1` and `FINTRACK_E2E_SNAPSHOT_DIR=<absolute scratch folder outside the
repo>`, run with `--update-snapshots`, then run again without the update variable against the same folder.

## Known layout defects

`known-defects.json` lists today's failing layout tests one by one: `id`, `route`, `width`, `check`,
`criterion`, `reason`, `fixedIn`. No pattern, range or list is allowed in `route`, `width` or `check`; the
V-2 test is written as width 844. `layout.pw.ts` has one `beforeEach` that calls `test.fail` when the running
test's title (`[check] route @width`, V-2 `@844x390`) is exactly equal to the title built from an entry
(`known-defects.ts`). A listed defect keeps the run green; a defect that gets fixed fails with "expected to
fail, but passed" until its entry is deleted, and any test that is not listed fails as usual. The file is
meant to be empty after the first responsive-fix phase.

`known-defects.pw.ts` (project `known-defects`) guards the file: every field is set, ids are unique, entries
are sorted by check, route, width, routes exist in `app.routes.ts`, no pattern characters; every entry matches
exactly one title from `playwright test --project=layout --list` (run from inside the spec, so the list is
what Playwright registers) and the number of titles that would get `test.fail` equals the number of entries;
the lookup is exact string equality; and a negative test injects an overflow into `/accounts` at 390 and
checks that the layout checks see it and no entry suppresses it.

K-8 (touch targets) only reports and never fails, so it cannot be an expected failure. The measured gaps are in
`known-report-only.json`, which the same spec checks for shape only.

## Fixture seeding

`seed.mjs` loads the invented statements in [fixtures](fixtures/README.md) into a fresh scratch
server through its public API and, with `--self-check`, compares what the app reports with
`fixtures/expected.json`. It uses Node built-ins only, refuses any address that is not
`http` on `127.0.0.1`, `localhost` or `[::1]`, and refuses a server that already has accounts.
It is not part of `npm run test:e2e`.

```
node e2e/seed.mjs <baseUrl> [--password <pw>] [--self-check] [--check-only]
```

The password defaults to the one `server.py` sets. Start the scratch server with
`FINTRACK_BREACH_CHECK=off` in its environment so setting the password makes no online lookup.

Optional environment overrides:

- `FINTRACK_E2E_PYTHON`: Python executable (defaults to the repo `.venv`).
- `FINTRACK_E2E_BROWSER`: browser executable (otherwise probes standard install paths).
- `FINTRACK_E2E_UI`: built `browser/` directory (relative paths resolve from the working directory).

Each UI wait is bounded to 30 seconds, CDP calls to 10 seconds, the whole run to 180 seconds.
Processes are stopped after the test. Successful runs remove their scratch directory;
failures print its path and retain a screenshot, page text, process log and synthetic state.
CI uploads the screenshot/text/log. This is one desktop happy-path smoke test, not a
cross-browser, accessibility or exhaustive workflow suite. Setup-code validation and
encrypted/malformed inputs remain in the backend and component tests.
