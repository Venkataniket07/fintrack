# Frontend architecture

Revised 2026-12-01 for D-UI-1 to D-UI-13 ([decisions.md](decisions.md) wins on any conflict). Planning only. This evaluates `frontend/` as it is and proposes a structure for the redesign. Nothing in the repo was changed; no package was installed in the project. **Dark-only** (D-UI-3); folders and components are created **when a screen first needs them**, not up front.

## 1. What is there today

All numbers **MEASURED** from the working tree on 2026-11-30 unless marked READ.

| Fact | Value |
|---|---|
| Framework | Angular 22.2, standalone components, signals, `OnPush`, lazy routes (READ `app.routes.ts`, `app.config.ts`) |
| Runtime dependencies | `@angular/{core,common,compiler,forms,router,platform-browser,cdk}`, `rxjs`, `tslib`, `@fontsource/ibm-plex-{sans,mono}` |
| Source | 154 non-spec `.ts` files, 101 `.spec.ts` files, about 6,900 lines of SCSS and about 5,900 lines of templates |
| Tokens | 76 custom properties, one block in `src/styles.scss`; **no hex literal in any component stylesheet** |
| Global element styles | `button`, `input`, `select`, `textarea`, `.field`, `.chips`, `.state`, `.skeleton`, `.error`, `.notice` in `styles/_controls.scss` (457 lines); custom listbox in `styles/_dropdown.scss` (175 lines) |
| Shell | `app.html/.scss/.ts` (grid shell, top bar, sidebar, menu sheet), `nav-sheet.ts`, `shared/nav-links.ts` |
| Pages | 12 route groups under `pages/` (accounts, auth, dashboard, history, imports, jobs, people, recurring, rules, settings, transactions, transfers) |
| Shared | about 30 files in `shared/` mixing **design-system pieces** (`badge`, `dropdown`, `empty-state`, `icon`, `dialog-frame`, `snackbar`, `info`, `load-failure`) with **domain pieces** (`tx-list`, `tx-detail`, `date-range`, `link-panel`, `similar-panel`, `money`, `inr`, `period`) |
| Charts | hand-drawn SVG templates in `pages/dashboard/dash-*.html`, maths in `dash-math.ts`; no charting library |
| Icons | hand-made `app-icon` component, 26 glyphs, no icon font |
| Overlays | `@angular/cdk` Dialog and Overlay |
| Responsive | about 31 width-based media queries on 8 different `max-width` values (900, 800, 760, 720, 640, 600, 1100, 1060) plus one `min-width`; **zero** `@container` rules, although `tx-list.scss` declares `container-type: inline-size` |
| Motion | one global reduced-motion kill with `!important` (`styles.scss`) |
| Tests | vitest with jsdom for components and services; one browser smoke test (`e2e/smoke.mjs`) that drives system Chrome over CDP with **no npm dependency**; CI runs `npm test`, `npm run build` and the smoke test |
| Build budgets | initial bundle 500 kB warning, 1 MB error (`angular.json`); a 5 kB per-component-style warning |
| Stale artefact | `frontend/dist/` (25 Nov) is not the current build; the audit built to a scratch folder |

## 2. Assessment

**Strengths to keep.** The token discipline is real (components use variables, not hex). The page and service split is clean. Standalone components with signals and `OnPush` are modern. Money formatting is correct and tested (`inr.ts` uses integer arithmetic and tests assert it). Charts are hand-drawn with a data table and an aria summary. a11y is above average (skip link, focus-visible, `aria-live`, axe clean per the audit). The app is offline-capable by construction (fonts bundled, no network). Test coverage by file is high (one spec for most components).

**Weaknesses that drive the redesign.**

1. **No semantic token tier.** Tokens name a colour (`--ft-ground`, `--ft-card`, `--ft-raised`) rather than a job, so any later theme would touch every use. A light theme is deferred (D-UI-3); the semantic tier is cheap insurance and makes names match jobs, nothing more.
2. **Responsive logic lives in about 31 ad-hoc media queries on eight different widths**, and the one component designed for container queries has none, which is the cause of the mobile Transactions failure.
3. **Global element styling** (`button {}`, `input {}`) with a header comment that component rules must carry the component attribute "so they win": a specificity workaround that will keep biting. It also leaks into the CDK overlay.
4. **`shared/` mixes layers.** Design-system pieces and domain pieces sit side by side, so there is no way to say "UI primitives must not know about transactions".
5. **Chart code is page-bound.** The SVG for bars, donut and coverage lives inside dashboard templates; it cannot be reused on Accounts, Recurring or Jobs and has no shared scale or palette module.
6. **Colour system incomplete for data.** `--ft-cat-*` fails the colour-vision validator; `--ft-kind-*` and `--ft-cat-*` overlap in intent; no stable entity to slot mapping.
7. **State patterns repeat.** Loading, error and empty markup is re-created per page around `.state`, `app-empty-state` and `app-load-failure`.
8. **No layout or visual regression check.** The audit's own detector missed the 589px overflow; CI cannot catch it.

## 3. Proposed structure

```
frontend/src/        (a folder is created by the first screen that needs it)
  styles/
    tokens/_primitives.scss     raw scales: neutral, gold, status, categorical slots, space, radius
    tokens/_semantic.scss       surface-*, text-*, action, pos/neg/warn, kind-*, focus, edge
    tokens/_themes.scss         the dark mapping (a later theme would be another block); prefers-contrast and forced-colors in P6
    tokens/_motion.scss         durations, easing, reduced-motion rules
    tokens/_breakpoints.scss    $bp-phone, $bp-tablet, $bp-desktop (SCSS only)
    base/_reset.scss  _typography.scss  _focus.scss  _utilities.scss  (sr-only, touch-action, overscroll)
    elements/_button.scss  _field.scss  _chip.scss  _table.scss  _dropdown.scss
    _index.scss                  forwarded by styles.scss
  app/
    ui/        design-system components; no services, no domain types
    charts/    bar-chart, ranked-bars, stacked-bar, sparkline, coverage-bar, chart-scale.ts, palette.ts
    shared/    domain pieces: tx-list, tx-detail, date-range, link-panel, similar-panel, money, inr, period, date
    pages/     unchanged route groups
    layout/    app shell: shell, rail, tab-bar, command-menu, nav-sheet, api-status, session-warning
```

> **Amended 2026-12-05 (owner decision after the P3 reconciliation).** The Dashboard and Transactions were built with their components inside `pages/*` and `shared/`; `ui/` and `charts/` were never created and are **not planned as directories**. Nothing below is to be moved to satisfy this section. The import-scanning spec is replaced by a one-time architecture conformance review (P3-23; status words and the gate record are in `implementation-plan.md` section 9). The tree and the rules below describe the *direction* to keep, not directories to create. Equivalents that exist: `amount` is `shared/money.ts` and `shared/inr.ts`; `state-panel` is `shared/empty-state.ts` and `shared/load-failure.ts`; the skeleton is the global `.skeleton`; the sheet presentation is `ft-sheet` in `shared/dialog-frame.ts`; chart pieces are `pages/dashboard/dash-*`; a shared callout is decided at P3-21.

Layering as intended (the rules the P3-23 review checks by reading imports; the dependency direction is the part that stays):

`pages` may import everything below; `layout` may import `ui`, `charts`, `shared`; `shared` may import `ui`, `charts`; `charts` may import `ui` and pure helpers only; `ui` imports nothing from the other four and no service. This mirrors the repo's one-way layering rule for the backend.

**Native-first primitives.** Buttons, inputs, selects, chips and tables stay as styled native elements driven by `data-variant`, `data-size` and ARIA attributes (`button[data-variant='primary']`), not wrapper components. Wrapping `<button>` and `<input>` in Angular components hurts form integration and a11y for little gain. Angular components are reserved for pieces with behaviour: `dropdown`/`combobox`, `dialog-frame` (dialog and sheet), `command-menu`, `inspector`, `tabs` if needed, `amount`, `stat`, `callout`, `meta-list`, `disclosure`, `state-panel`, `skeleton`, `empty-state`, `snackbar`, and the charts.

**Container queries** for everything inside `main`; viewport queries only in `layout/`.

**Migration by aliasing.** The old token names stay as aliases of the new semantics until the last use moves, then are deleted in one commit; no big-bang rename. Files are moved with `git mv` **when touched**, not in one sweep, so history stays readable. **No abstraction without a user.** A primitive, chart component or folder is created by the first screen that needs it; nothing is built speculatively, and a working component is not rebuilt without a measurable benefit.

## 4. Retain, refactor, replace, build

| Item | Decision | Why |
|---|---|---|
| Angular 22, standalone, signals, `OnPush`, lazy routes | **Retain** | sound and current |
| Services, models, `api-error`, `load-state`, auth, session code | **Retain** | not part of a visual redesign; backend contracts unchanged |
| `inr.ts`, `money.ts`, `date.ts`, `period.ts`, `range.ts` | **Retain** | correctness-critical and tested |
| `dash-math.ts` and its spec | **Retain** | financial logic |
| `@angular/cdk` Dialog, Overlay | **Retain** | dialog and sheet build on it |
| `@fontsource/ibm-plex-*` static | **Retain** | offline, known |
| Tokens in `styles.scss` | **Refactor** | split into primitive and semantic tiers, dark only; keep aliases |
| `_controls.scss` | **Refactor** | split into `elements/` as screens touch it; replace the specificity workaround with attribute selectors, and use `@layer` only if the workaround blocks a screen |
| `_dropdown.scss`, `dropdown.ts` | **Refactor**, then maybe replace | rebuild keyboard model on `@angular/aria` only if the spike pays (section 5) |
| `tx-list` | **Refactor** | add container queries, two layouts, amount rules |
| `tx-detail`, `date-range`, `link-panel`, `similar-panel` | **Refactor** | restyle; become inspector or sheet content |
| `dialog-frame`, `snackbar`, `empty-state`, `badge`, `info`, `load-failure` | **Refactor** (superseded: done in place, not moved; 2026-12-05 amendment) | stay in `shared/`; sheet presentation added to `dialog-frame` (`ft-sheet`); no move to `ui/`; callout decided at P3-21 |
| `app-icon` | **Retain and grow** | 26 to about 40 glyphs; no dependency |
| `dash-*` chart templates | **Replace**, during the Dashboard step (done: the rebuilt `dash-*` components stay in `pages/dashboard/`, not `charts/`) | with chart components reading the same computed models; text never scales |
| `.state`, `.skeleton`, `.error`, `.notice` globals | **Replace** | with `state-panel`, `skeleton`, `callout` |
| Eight media-query widths | **Replace** | three SCSS breakpoints plus container queries |
| Global reduced-motion kill | **Replace** | per-property rules |
| Page templates (all 12 groups) | **Refactor** | restructure per [screen-redesign.md](screen-redesign.md), keep selectors and ARIA names that e2e and specs use unless a spec is deliberately updated |
| Shell (`app.*`) | **Rebuild** | new layout: rail, command bar, tab bar |
| Command menu (P5), inspector pane, bottom bar, `stat`, `callout`, `meta-list`, `disclosure`, `state-panel`, `skeleton`, chart components | **Build incrementally**, each inside the first screen that needs it | do not exist |
| Layout, accessibility and visual regression checks | **Build in V0** (Playwright, axe-core) | none exist |
| Light theme | **Not built** (deferred, D-UI-3) | |

## 5. Libraries and dependency measurement

New **runtime** dependencies need your approval ([ADR 2](../adr/0002-upgrade-scope-and-policy.md), `CLAUDE.md`, D-UI autonomy rules). Approved in D-UI-4: `@playwright/test` and `axe-core`, **dev only**.

### 5.1 How sizes are compared (one protocol)

The first draft mixed gzip sizes of partial bundles, font file sizes and a percentage of the build budget, which are not comparable. From now on:

| Kind of dependency | Measure | Compared against |
|---|---|---|
| **JavaScript shipped to the browser** | esbuild bundle of **only the imports the app would use**, `--minify`, ESM, browser platform; report **raw minified bytes, gzip and brotli** for each, same machine, same esbuild version, versions recorded. The decisive figure is the **delta in `ng build` initial raw size and estimated transfer size** with the dependency added in a scratch copy of the app (never in the repo) | the same two numbers from today's build, recorded in V0.8. Angular's `initial` budget (500 kB warning, 1 MB error in `angular.json`) is checked against the **raw** output size, which the build prints beside the estimated transfer size (confirm from the V0 build output) |
| **Fonts** | woff2 bytes per used subset and weight | today's static files; fonts are assets, not part of the `initial` JS budget |
| **Dev-only tools** | install size on disk, install seconds and CI seconds added; **nothing enters the bundle** | the CI time budget in the plan (under 8 extra minutes) |

**Status of the earlier numbers.** The charting figures below (ECharts, Chart.js, uPlot, d3, Observable Plot) were **gzip sizes of esbuild-minified bundles** measured by the same method on 2026-11-30, so they are comparable with each other. They are **not** comparable with the 500 kB budget, which is raw, so the earlier statement "33 to 39% of the budget" is withdrawn: raw sizes were not recorded. This does not change any verdict, because every charting library is rejected or deferred on grounds that do not depend on size (licence, canvas accessibility, no need, extra peers). The font and icon numbers are different kinds of measure (woff2 file bytes; a gzip of a three-icon bundle) and are shown as such. **Re-measure with this protocol only a candidate that is still live**: today that is `@angular/aria`, in the P3 spike.

### 5.2 Candidates

| Candidate | Licence | Angular 22 | Measure and value | Status | Verdict |
|---|---|---|---|---|---|
| `@playwright/test` | Apache-2.0 (VERIFIED, 1.65) | n/a, dev only | install size and CI time: **to be measured in V0.1** | approved (D-UI-4) | **Adopt (dev).** `toHaveScreenshot()`, layout and a11y runner, trace viewer. Baselines are per browser and platform: generate on CI Ubuntu |
| `axe-core` | MPL-2.0 (from memory; confirm in V0.1) | n/a, dev only | install size: **to be measured in V0.1** | approved (D-UI-4) | **Adopt (dev).** Run directly, injected into the page. `@axe-core/playwright` is a separate package and is **not** approved |
| `@angular/aria` 22.3.0 | MIT (VERIFIED) | peer `core ^22 \|\| ^23`; **`cdk` pinned exactly to 22.3.0** (VERIFIED) | **UNKNOWN** until measured by 5.1 in a scratch Angular app | **evaluate separately** (D-UI-4): spike at the first step that needs a listbox, combobox or menu (P3) | **Spike, then decide.** Headless (all CSS stays yours); listbox, combobox, menu, tabs. Forced-colors and reduced-motion behaviour UNKNOWN. Adopt only if it removes more code than it adds and keeps today's `dropdown.ts` behaviour |
| `@angular/material` 22.3.0 | MIT | `^22 \|\| ^23` | UNKNOWN | defer | Fallback only; its look fights the design |
| `ng-primitives` 0.132.0 | Apache-2.0 | `^21 \|\| ^22`, new `@floating-ui/dom` peer | UNKNOWN | defer | Pre-1.0; overlaps `@angular/aria` |
| Spartan UI | MIT | `>=21 <23` | n/a | **reject** | Tailwind-based |
| PrimeNG 22 | **PrimeUI licence, key required** | `^22.1` | n/a | **reject** | Not permissive |
| Taiga UI 5 | Apache-2.0 | `>=19` | n/a | **reject** | Own design language, many peers |
| ECharts 6 | Apache-2.0 | via ngx-echarts `>=22` | gzip, esbuild-minified: 164 to 195 kB | **reject** | Size is not the deciding reason: a few hundred lines of SVG already do the job |
| Chart.js 4 + ng2-charts | MIT | ng2-charts `>=22` | gzip: 65 to 72 kB | **reject** | Canvas, weak screen-reader story |
| uPlot | MIT | n/a | gzip: 23 kB | **reject** | Canvas; last release March 2025 |
| `d3-scale` + `d3-shape` | ISC | n/a | gzip: 15.6 kB (linear, band, line, area); 21.9 kB with time, arc, pie | defer | Only if tick or arc maths becomes a burden |
| Observable Plot, Highcharts, ngx-charts | ISC, **proprietary**, MIT | varies | Plot gzip: 94 kB | **reject** | Size, licence, extra peers |
| `@fontsource-variable/ibm-plex-sans` | OFL-1.1 | n/a | woff2: latin 45.7 kB plus latin-ext 31.0 kB; Mono has no variable package | **dropped** (not approved, D-UI-11) | Static Plex stays |
| Storybook for Angular 10.6 | MIT | `>=18 <23` | dev only | defer | Peers conflict with a zoneless `@angular/build` project |
| `@ng-icons/*`, `@lucide/angular` | MIT, ISC | `@ng-icons/core` `>=22` | gzip: 423 B for 3 icons | defer | The hand-made set is enough |

**Recommendation.** Add `@playwright/test` and `axe-core` in V0 (dev), and no runtime dependency. Run the `@angular/aria` spike in a scratch folder outside the repo.

### 5.3 Playwright and the existing CDP checks

The repository has one CDP-driven browser test: `e2e/smoke.mjs` (290 lines) on `e2e/server.py` (39 lines). Two frameworks must not be maintained for the same job.

| Piece | Owner after V0 | Why |
|---|---|---|
| Isolated server, temporary database, seeding through the API (`server.py` and the seed step) | **shared**, framework-neutral | works for both; it is the part worth keeping |
| Layout, accessibility and visual checks (new) | **Playwright** | the runner, screenshots, traces, projects per width and `test.fail()` for known defects come with it; a CDP version would re-implement them |
| The happy-path smoke (login, CSV upload, confirm, undo, history, reload) | **Playwright**, if the port reaches parity with the README checklist within 2 days (V0.7); otherwise stays on CDP | one framework is the goal; the file is small, so a port is cheap |
| System Chrome | Playwright can use an installed browser through its `channel` or `executablePath` option (documented capability, **UNVERIFIED** on this machine); CI uses Playwright's bundled Chromium so baselines are reproducible | local runs can skip the download |

If the port fails, the boundary is fixed and written in `e2e/README.md`: CDP for the smoke only, Playwright for everything else. There is no third option.

**Zero-dependency checks that stay zero-dependency:** `check:contrast` (Node) and the `no-literal-colour` spec (vitest).

## 6. Design-system code contract

1. **Inputs only describe appearance.** Presentational shared components take `variant`, `size`, `tone`; they never take services (the former `ui/` rule, kept without the directory).
2. **Every component documents its state matrix** in its spec (default, hover is CSS only; focus, disabled, loading, error, selected asserted through attributes).
3. **Specs assert semantics, not pixels.** Roles, names, `aria-*`, keyboard behaviour in jsdom; pixels belong to the layout and visual checks.
4. **No colour literal in component SCSS** (mandatory): the `no-literal-colour` spec (V0) fails on `#[0-9a-f]{3,8}` in `src/app/**/*.scss`. Off-scale spacing is an advisory review note, not a test.
5. **Module READMEs** are updated in the same commit as behaviour changes, per the repo rule. The planned `ui/README.md` is not created (no `ui/`); the P3-23 note lists the shared pieces and links to [design-system.md](design-system.md).
6. **Comments say why only.** No task or phase IDs in code. This file and the plan are the only places the redesign is referenced.

## 7. Remaining architectural risks

Ordered by how likely they are to cost time or cause a defect, after the 2026-12-01 decisions.

| # | Risk | Mitigation | Residual |
|---|---|---|---|
| 1 | **Playwright and vitest collide** (same `*.spec.ts` naming, shared tsconfig) or `npm ci` gets slower | `*.pw.ts` naming, separate config under `e2e/`, V0 checks that `npm test` runs the same specs plus one | low |
| 2 | **Visual baselines drift between machines**; local Windows renders differ from CI Ubuntu | baselines made only on CI with Playwright's bundled Chromium; local runs skip visual; thresholds recorded | medium: font hinting can still differ after a runner image update; the manual regenerate job is the fix |
| 3 | **Supply chain and CI browser download** from two new dev dependencies | exact pins, lock diff reviewed, no install scripts expected (checked in V0.1), nothing ships | low |
| 4 | **Moving files breaks import paths** in 100+ specs | `git mv` per component, when touched, one commit each | low |
| 5 | **Container queries on `tx-list`** change the layout inside the Dashboard dialog too | test both container widths in V1 and P3 | low |
| 6 | **Alias mistakes** change a colour silently | computed-value parity spec in P2; baseline diff | low |
| 7 | **Chart text legibility**: containers sized by `ResizeObserver` need a first paint before the width is known | render a skeleton at the final height first; unit-test `layout(width, data)`; layout check reads rendered font sizes at 320 | medium: first-paint flicker is possible |
| 8 | **The Transactions inspector across breakpoints**: one content, three containers (pane, dialog, sheet); focus can be lost on resize | one content component, one focus-return rule, a resize spec | medium, the largest single interaction risk |
| 9 | **List semantics**: a list of `<button>` rows with `aria-current` is valid but may be slow to tab through; a roving-focus alternative is custom | the NVDA pass decides; start simple | medium until tested with a screen reader |
| 10 | **Single-key shortcuts** fail WCAG 2.1.4 if global | scoped to focus plus a Settings switch (D-UI-16) | low once built as specified |
| 11 | **`@angular/aria` coupling**: `cdk` is pinned exactly to 22.3.0, which constrains the project's own `^22.2.4` range | spike before adopting; keep the existing `dropdown.ts` as the fallback | unknown until measured |
| 12 | **Display serif** may not exist with lining, tabular figures and ₹ | optional by design; Plex fallback | none, by construction |
| 13 | **Category colour table drifts** from `categories.yaml` as the owner edits categories | unmapped keys show as Other (harmless); a script lists unmapped shipped keys | low |
| 14 | **Reduced-motion change** alters existing animations | per-property rules and a spec; review in the visual step | low |
| 15 | **Estimates are unmeasured**; the Transactions and People steps are the most uncertain | re-forecast after P1 and 3.1 from actual days | medium |
| 16 | **Scope creep from Track F**: filtered totals, accept selected and mark reviewed need backend contracts, writes or a migration | kept on a separate track with their own decisions (D-UI-15, D-UI-17) | contained |
| 17 | **These docs are git-ignored**, so a committed README cannot link to them and a fresh clone has no design spec | D-UI-14 (docs policy) | open until decided |

## 8. Contracts preserved

The visual redesign changes **no** endpoint, model or stored value. `frontend/src/app/models/*`, `*.service.ts`, `api-error.ts`, `auth.*` and the `/api` proxy are out of scope. Anything that needs a backend answer (for example filtered totals that exclude transfers), a write, or persisted state is on the functional track, not here; the table of which features need which is in [implementation-plan.md](implementation-plan.md#31-which-proposed-features-need-a-backend-contract-a-write-or-persistence).
