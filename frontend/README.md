# frontend

The FinTrack screens: Angular 22, standalone components, signals, the Angular CDK for dialogs, vitest for
tests. It talks only to the backend's `/api` and makes no other network call (fonts are bundled from
`@fontsource`). In production the backend serves the built files from the same port; see `backend/app/api/ui.py`.

## Structure
| Path | Purpose |
|---|---|
| `src/app/app.routes.ts` | The routes and the two nav lists (`NAV`, `NAV_SETUP`); pages load lazily, all but login and setup behind `authGuard` |
| `src/app/app.ts`, `nav-sheet.ts`, `shared/nav-links.ts`, `shared/api-status.ts` | The shell: a top bar (logo to the Dashboard, profile menu with Log out) over a 232 px left sidebar of `app-nav-links` and the API status. There is no Dashboard item, the logo is the way home. Under 1100 px the sidebar is hidden and the menu button opens `NavSheet`, a dialog with the same links. "Import a statement" and "Back up now" link to their pages for now |
| `src/app/*.service.ts` | One service per API area (accounts, imports, history, transactions, transfers, recurring, parties, people, report, categories, backup) (HTTP calls, and signals for the state a screen shares) |
| `src/app/auth.*` | Session state, the guards, and the interceptor that sends the user to the login on a 401 |
| `src/app/session-sync.ts` | A BroadcastChannel that tells the other tabs of this browser about a login, a logout or a request. The shell listens; a logout ends the tab, a login is checked with the API first, a request restarts the idle count |
| `src/app/session-clock.ts` | When this tab thinks the idle and absolute limits are reached, counted from the server's last answer and the requests since. It only counts; no timer ever makes a request, and a tab that was hidden for 30 s or more asks the server when it is shown again |
| `src/app/session-warning.ts` | The notice that floats above the shell: "Still there?" two minutes before the idle logout, "Save your work" ten minutes before the absolute limit. At an idle limit under five minutes the notice waits for half the visible time, so it is not on all the time. The limits are set on Settings (`pages/settings/session-limits.*`, `settings.service.ts`): the API gives the values and their ranges, the page holds no numbers, and a change applies to open logins. A screen reader hears it at 2:00, 1:00 and 0:10 only. "Stay logged in" is the one request it makes |
| `src/app/relogin.ts`, `relogin-dialog.*` | The login box over the page: one box for reads that fail together, answered by a login or by "Go to the login page". Another tab's logout closes it |
| `src/app/shared/dialog-frame.ts` | The frame of a form or information popup: title, Close button, content. `FRAME_CONFIG` names its panel `ft-sheet`, which the stylesheet turns into a bottom sheet under 640 px. A caller adds `restoreFocus` (the button that opened it) |
| `src/app/shared/info.ts` | The "i" button (`<app-info topic="...">`) next to a page title and the words it shows (`INFO`): one sentence, "How it works", "Good to know". It stands in for sub-headers and explainer paragraphs |
| `src/app/shared/result-dialog.ts` | `ResultService.show()`: the answer to Find transfers, Find repeats again, Find matches and Back up now, as an alert dialog with an optional "Show them" link. No spinner |
| `src/app/shared/snackbar.ts` | `Snackbar.show(text, undo?)`: the small note after a save, gone after six seconds, with Undo where one exists. `<app-snackbar>` sits in the shell |
| `src/app/models/` | Types that mirror the API responses one-to-one |
| `src/app/pages/<name>/` | One folder per screen: component, template, styles and spec. `pages/settings` changes the password (`POST /api/auth/password`): a 403 is a wrong current password and keeps you logged in; a 401 there is the session ending, so it opens the login box like any write. It also holds the optional recovery code (`pages/settings/recovery-code.*`, `/api/settings/recovery`): turning it on asks for the current password (a 403 is a wrong one, a 429 a wait) and shows the code once, kept only in the component until "I have stored it" and never in browser storage; turning it off needs no password. The login page has the other half: "Use a recovery code" in the forgot-password fold swaps the form for the code and a new password (`POST /api/auth/recovery/use`; a 401 there is a wrong code, so the form handles it). A wrong code and a wrong password share one wait on the page, and a good code starts no session: the page goes back to the log in |
| `src/app/shared/` | Pieces more than one screen uses: transaction list and detail dialog, link and similar-rows panels, money and date formatting, badge, icon |
| `src/app/testing/` | Fixtures that build API responses for specs. `font-sizes.spec.ts` reads the style sources and fails on any raw px `font-size` outside `styles.scss`; `node-fs.d.ts` types the few Node calls it needs. `tokens.spec.ts` reads `styles.scss` and checks the contrast of each text and control pair (4.5:1 and 3:1) and that the type, spacing and motion steps exist; `leave-animation.spec.ts` shows that an element with `animate.leave` is gone at once in a spec |
| `src/styles.scss`, `src/styles/_controls.scss` | The tokens (hex values only here) and the controls every page shares. Colours have one job each: white for actions and focus, blue (`--ft-select`) only for the selected data, amber (`--ft-warn`) for a decision or no statement, green for money in, red for money out. Text uses `--ft-fs-*` with its `--ft-lh-*` (12, 13, 14, 16, 20, 24, 32), weights `--ft-fw-*`, spacing `--ft-space-*` (4 to 48), motion `--ft-dur-*` and `--ft-ease`. One face (IBM Plex Sans, digits tabular), Plex Mono for IDs and narrations; an amount (`.ft-amount`, `money`) is Plex Sans. A route change fades the page in over 150 ms |

## Commands
Run from the repository root; they pick a suitable Node for their own run.
- `.\tasks.ps1 dev-ui`: dev server on http://localhost:4300, proxying `/api` to the API on 127.0.0.1:8000 (`proxy.conf.json`). Start `dev-api` too.
- `.\tasks.ps1 build-ui`: production build into `dist/frontend/browser`, which `run` serves.
- `.\tasks.ps1 test-frontend [name]`: all specs, or `**/<name>*.spec.ts`.
- Format with Prettier (`.prettierrc`); there is no lint target.

## Conventions and gotchas
- **Money is integer paise.** Show it with `formatInr` / the `inr` pipe (`shared/inr.ts`) or the `money` component (`shared/money.ts`); do not convert to floats for arithmetic.
- **Dates are ISO text.** They are formatted from the text (`shared/date.ts`) and never turned into a `Date` and back, so a time zone cannot move a day.
- **Errors from the API** arrive as `{code, message}` (or a plain message from a few routes). The UI reacts to `code`, and shows `message` as written.
- **Possible misses.** The Transfers page has a tab of pairs the matcher could not offer (same amount, same day, no sign they are the user's own). Yes links the pair by hand, No hides it for good, Skip only moves it to the end for this visit; each answer is final and is kept as an answer key. A pair is drawn as two legs, the debit in the expense colour with a minus, the credit in the income colour with a plus, as on the other screens. Narrations are shown whole here and on the Confirmed tab, because they are the evidence for the answer.
- **A 401 from a data route ends the session.** `/api/auth/*` answers 401 for a wrong password, which the login form shows itself. A refused read (GET) opens a login box over the page (`relogin.ts`) and is asked again after a good login; the page, its filters and typed text stay. A refused write opens the same box but is never sent again: the page gets the failure and says "Not saved · Retry", keeps the typed text or the choice, and Retry sends it once. This holds for the row detail panel (category, person, note, similar rows, undo link) and for Import; the box says a change was not saved. Only the app shell reads the logged-in signal, and a refusal leaves it true (`lapsed()` just stops the time count), so the navigation and the page stay under the box; `app.relogin.spec.ts` opens every page that way.
- **Suggestions are not applied.** Transfers, categories, recurring series and people change nothing until the user confirms.
- **Models and the API move together.** Change a type in `models/` in the same change that alters the response it mirrors, and update the module README of the backend router.
- **Specs sit beside the code** and use `HttpTestingController`; an unexpected request fails the spec.
