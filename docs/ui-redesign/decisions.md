# Decisions

Status date: 2026-12-01. Planning only. This file is the **single source of truth** for what is approved, deferred, rejected or still open. If another file in this folder disagrees with it, this file wins and the other file is a bug to fix.

Companion files: [implementation-plan.md](implementation-plan.md) (phases, scope, estimates, V0), [design-system.md](design-system.md), [frontend-architecture.md](frontend-architecture.md), [screen-redesign.md](screen-redesign.md), [acceptance-criteria.md](acceptance-criteria.md), `design-directions.md` (local only), `audit-validation.md` (local only).

Nothing here authorises implementation. Implementation starts only when you say so; V0 is specified in [implementation-plan.md](implementation-plan.md#p0-v0-baseline-and-regression-infrastructure).

## 1. Approved

| ID | Decision (your wording, shortened) | How it is applied |
|---|---|---|
| **D-UI-1** | Direction: **C (Premium Financial Workspace) with A's data-visualisation principles and B's mobile interaction patterns** | The identity, shell and workspace model come from C; ranked bars, sparse labels and the container-query transaction table from A; two-line rows, bottom bar and the "needs a look" card from B. |
| **D-UI-2** | Remove the obsolete mockup-replication rule from `CLAUDE.md`; supersede the matching memory note; follow the new design system and direction instead | **Done in this change**: the `CLAUDE.md` line is replaced and the memory note `replicate-mockup-closely` is superseded. `frontend/README.md` still says "as in the mockup" in several places; those sentences describe what is built today and are corrected in the module README of each screen when that screen is redone, not in one sweep. |
| **D-UI-3** | **Light mode deferred indefinitely. FinTrack stays dark-only for this upgrade.** The token architecture stays able to support another theme, without implementing or testing one now | All light values, the theme toggle, `data-theme`, theme storage and both-theme checks are **removed from scope**. Tokens keep the primitive, semantic split so a theme is a mapping later. The light columns in `design-directions.md` (local only) are kept as a record only. |
| **D-UI-4** | Add `@playwright/test` and `axe-core` as project-local **dev** dependencies; manifest and lock changes for them are permitted; no unrelated upgrades. Evaluate `@angular/aria` separately through its spike | Both land in V0 (not at the end). `@axe-core/playwright` is a **different package and is not approved**: axe-core is injected and run directly. Transitive packages that `@playwright/test` brings (`playwright`, `playwright-core`) are part of the approval; nothing else. The `@angular/aria` spike runs in a scratch folder outside the repo, at the first step that needs a listbox, combobox or menu (P3). |
| **D-UI-5** | Drop `.00` on exact-rupee **summary** figures. Never round money. Keep two decimals in transaction and financial detail views | Interpretation (confirm if wrong): `whole` applies to the hero figure, stat tiles, chart value labels and category totals on the Dashboard. Two decimals everywhere else: transaction lists, the inspector, account balances, import check figures (opening, debits, credits, closing), recurring amounts, rule previews. |
| **D-UI-6** | Filtered transaction totals are approved as a **separate functional enhancement**; define and validate the financial semantics before implementation | Track F item **F3**. It is not built, mocked as final, or estimated inside any visual phase. Open questions are in [section 4](#4-decided-later-deferred-and-still-open). |
| **D-UI-7** | Defer payee casing changes. Preserve original narration | Dropped from scope. Payees are shown as the app shows them today. |
| **D-UI-8** | Defer sentence-style rule **editing**. Improve the presentation of existing rules first | Rules are shown as sentences (read-only display from the existing `words()` helper); the existing edit dialog stays. Track F item F5 is deferred. |
| **D-UI-9** | Replace the donut with **ranked horizontal bars**; use a **stacked bar** for income allocation | Built with the Dashboard in P3. |
| **D-UI-10** | Keep tracked uppercase labels **selectively**: short brand labels, hero metric labels and selected section identifiers. Sentence case for charts, navigation, buttons, forms, tables and transaction content | Rule for the design system: tracked caps are allowed only in those three roles, at most 3 words, 12px or larger, text contrast unchanged. Anywhere else is a defect. |
| **D-UI-11** | Keep IBM Plex Sans and Mono. **Evaluate** an optional display serif for headline figures and titles; it must pass lining-numeral, tabular-numeral, rupee-glyph and responsive rendering tests; bundle locally; fall back to IBM Plex if unsuitable | Evaluation is a bounded task in P2 (outside the app, then in a scratch page). No face is chosen yet; none is verified. The variable-font option is **not approved** and is dropped; static Plex files stay. |
| **D-UI-12** | Remove the mandatory taste-skill invocation from `CLAUDE.md`. Use **all five** installed design skills as reference rubrics, not authoritative rules. Do not execute unreviewed hooks, binaries or scripts | **Done in this change** (`CLAUDE.md`). A rubric finding becomes a requirement only if this folder adopts it; see the mandatory and advisory split in [section 6](#6-mandatory-requirements-and-advisory-preferences). |
| **D-UI-13** | Keep the installed skills and `skills-lock.json` project-local and uncommitted | **Restored 2026-12-02 (P0-R).** A 2026-12-01 note recorded an instruction to track them; at G-P0 the owner restated D-UI-13 as the approved policy and ordered the third-party skills untracked. See section 7, item 6. |

### Agent autonomy once implementation is authorised

| Kind | Rule |
|---|---|
| Small, low-risk implementation choices (naming, internal structure inside the approved design, spacing within the scale, which test to write) | Decided without asking |
| Significant architectural change, financial-logic change, **runtime** dependency, database change, major departure from the approved direction | **Approval first** |
| Application shell, Dashboard, Transactions, Rules | **Your visual approval** of a rendered mockup before the screen is built, and again on the built screen |
| Secondary screens (Accounts, Import, Recurring, Transfers, People, Jobs, Setup/auth, Settings) | Built autonomously from the approved design system; escalate only for a significant deviation |

## 2. Deferred

| What | Until | Note |
|---|---|---|
| Light theme (and a theme toggle) | indefinitely (D-UI-3) | token architecture keeps it possible |
| Payee casing policy (F7) | later (D-UI-7) | narration is never altered |
| Rule sentence editor (F5) | later (D-UI-8) | display only for now |
| Bulk selection and bulk categorise (F8) | after P5, own design | a write path with manual-category rules |
| `@angular/aria` adoption | spike result (P3) | evaluate separately (D-UI-4) |
| Display serif | P2 evaluation (D-UI-11) | fall back to Plex |
| Variable Plex fonts, `@ng-icons` / Lucide, `d3-scale`/`d3-shape`, Storybook | not needed | revisit only with a measured reason |
| Virtualised transaction list | only if a 5,000-row measurement justifies it | |
| `R` (mark reviewed) and any other new persisted state | until you decide ([section 4](#4-decided-later-deferred-and-still-open)) | `schema.sql` has no reviewed flag (MEASURED by grep) |
| Layering spec for `ui/` `charts/` `shared/` folders | when those folders exist | not a V0 deliverable |
| Filtered-totals semantics (D-UI-15) | the filtered-totals functional task | Track F, F3 |
| Category colour families (D-UI-19) | Dashboard mockup approval | a proposal until then |

## 3. Rejected

| What | Why |
|---|---|
| Donut as the default part-to-whole chart | cannot be decoded without its table (D-UI-9) |
| Storing a colour slot on categories | would need a database change; colour comes from a code table keyed by category key ([design-system.md](design-system.md#4-chart-palettes)) |
| Rank-based category colours | repaint when the period changes |
| ECharts, Chart.js, uPlot, Observable Plot, Highcharts, ngx-charts | size, licence or canvas accessibility; the hand SVG stays |
| Spartan, PrimeNG (licence key), Taiga UI | Tailwind base, licence, own design language |
| Angular Material, ng-primitives | deferred as fallbacks only; not adopted |
| `@axe-core/playwright` | not approved (D-UI-4); axe-core is used directly |
| "Accept all" on Recurring | would apply suggestions by itself; "Accept selected" with Undo is a Track F item |
| The taste skill's Stop hook, impeccable's downloaded binary and report upload, hallmark's settings installer and image API, unslop's transcript harvester | unreviewed code with authority over the session (D-UI-12) |
| Treating any installed skill as authority | rubrics only |
| Generated or rank-derived chart hues, a seventh hue | the seventh and later categories use the neutral Other plus a label |

## 4. Decided later, deferred, and still open

### 4.1 Decided on 2026-12-01 (second round)

| ID | Decision | How it is applied |
|---|---|---|
| **D-OPS-1** | Approve the five project-local subagents and create them | Written to `.claude/agents/` (local, git-excluded): `mechanical-worker` and `test-validator` on Haiku, `implementation-engineer` on Sonnet, `architecture-reviewer` and `design-reviewer` on Opus. The two reviewers have **no** Bash, Write or Edit tool, which is the technically enforced read-only; they receive diffs, test output and screenshots as files. Smoke results: `model-allocation.md` (local only) |
| **D-OPS-2** | Persistent routing instructions in `.claude/agents/`, a concise section in `CLAUDE.md`, and a project memory pointer | Done (local files) |
| **D-OPS-3** | One local commit per validated task or cohesive task batch; only the orchestrator commits; existing attribution policy kept | In force: no `Co-Authored-By` or other attribution line (project memory rule), no push |
| **D-OPS-4** | Prepare a scratch branch for CI validation; ask separately before pushing, showing the outgoing commits and files | Work is on the local branch `ui/p0-baseline`. Nothing is pushed. CI-only checks stay **pending** until actually run in CI |
| **D-OPS-5** | Authorise P0 only; stop at G-P0 | P1 and Track F are not started |
| **D-UI-5** | Confirmed: drop `.00` on exact-rupee hero figures, summary tiles, chart labels and Dashboard category totals; two decimals in detailed financial views; never round paise | The interpretation in section 1 stands |
| **D-UI-14** | Approve tracking finalised design specifications, decisions and ADRs; keep research, prototypes, audit screenshots and temporary artefacts local | Policy in [section 7](#7-documentation-version-control-policy-approved) |
| **D-UI-16** | Focus-scoped shortcuts and a disable setting | Applies to P5 (and Track F10); no work before P5 |
| **D-UI-18** | Migrate the CDP smoke test to Playwright **if existing coverage and assertions are preserved**; otherwise keep a clearly documented responsibility boundary | P0-15 and P0-16 apply it with the item-by-item parity table as the test |
| **D-UI-20** | Version-pinned Playwright browser downloads in CI | P0-14 |
| **D-UI-21** | Commit deterministic screenshot baselines generated in CI from invented data | After a CI run is approved and executed (P0-17) |

**Model-allocation adjustments (2026-12-01).** The task-based routing policy is kept, with no model-distribution quotas. P3-12, P3-18 and P3-22 no longer require Opus: Sonnet makes the initial review, you approve the rendered screens, and Opus is used only when escalated. The `whole` formatter change (P1-09) needs no mandatory Opus review if the formatter is unchanged and exact-value regression tests pass. Opus reviews remain for significant architecture, financial semantics, security and the final independent audit. Independent Haiku tasks are batched where appropriate. Sonnet stays the primary orchestrator.

### 4.2 Deferred by you

| ID | Question | Until |
|---|---|---|
| **D-UI-15** | Filtered-totals semantics (F3) | the filtered-totals functional task |
| **D-UI-17** | Persisted review status (`R`, "mark reviewed") | decided later; nothing is built |
| **D-UI-19** | Category colour families | approval of the Dashboard mockup |

### 4.3 Still open

None blocks P0. The one marked "before P3" blocks the shell, Dashboard, Transactions and Rules.

| ID | Question | Recommendation | Needed by |
|---|---|---|---|
| (none open for P0) | | | |

Open facts I could not verify (not decisions): whether Playwright can drive the installed system Chrome on this Windows machine without a download (supported as a `channel` in Playwright's documentation; recorded by P0-06); the size of `@angular/aria` in this app (**UNKNOWN** until the spike); real rendering of any candidate serif.

## 5. Out of scope for this upgrade

Anything that changes what is calculated or stored; a logo redraw beyond the existing mark; marketing pages; real-device, user or screen-reader testing by anyone but you (the plan asks you for one hands-on round in P6); cross-browser support beyond Chromium.

## 6. Mandatory requirements and advisory preferences

The redesign mixes two kinds of rule. They are kept apart so that a taste rule never blocks a release and a correctness rule never gets traded for looks.

| Class | Examples | Effect |
|---|---|---|
| **Mandatory** (a gate; a failure blocks the phase) | financial correctness (F-1 to F-9); no horizontal overflow at the standard widths 320, 390, 820 and 1440 (V-1, amended 2026-12-07; other widths only as targeted checks); contrast (4.5:1 text, 3:1 UI edges and marks); keyboard operability and visible focus; WCAG 2.2 AA target size (24px minimum, 44px on coarse pointers for primary controls); valid ARIA; meaning never colour-only; amounts never clipped or rounded; rows left out of totals visible and labelled; manual category never overwritten; suggestions never self-applied; no real data in tests or docs | scripted or spec-tested where possible |
| **Advisory** (a design preference; may be overridden with a one-line written reason in the commit) | one filled primary per view; no card inside a card; label only the latest and highest bar; "max 5 destinations"; content cap of 1280px; "nothing but transform and opacity animates"; type ratio; the taste skill's spacing and hero rules; hallmark's word budgets; impeccable's "no big-number template" | reviewed, never a failing test |

Specific rules relaxed from the first draft because they could harm function or accessibility: the 1280px content cap no longer applies to the Transactions workspace (list plus inspector may use more width); "label only the latest and highest" yields to "label every bar if all labels fit without collision at 12px or more"; "one filled primary per view" is a review note, not a scripted check; "no dead area beyond 400px" is dropped.

## 7. Documentation version-control policy (approved)

**Approved 2026-12-01 as D-UI-14.** Finalised design specifications, decisions and ADRs are tracked; research, prototypes, audit screenshots and temporary artefacts stay local. Nothing here is a runtime change.

1. **Tracked:** `decisions.md`, `design-system.md`, `acceptance-criteria.md`, `implementation-plan.md`, `frontend-architecture.md`, `screen-redesign.md`, and one new ADR, **`docs/adr/0004-ui-redesign-direction.md`** (context, decision, consequences, summarising D-UI-1 to D-UI-21 and the operational decisions). The number is 0004 because `0003-rules-engine-in-the-database.md` already exists (the first draft said 0003).
2. **Local only:** `audit-validation.md`, `design-directions.md` (working papers), `task-breakdown.md` and `model-allocation.md` (operational inventories that carry status and local routing details), `prototypes/`, `screens/`, `evidence/`, `baseline/` and the `.claude/` folder and `CLAUDE.md` (already excluded in `.git/info/exclude`).
3. **How:** `.gitignore` gains `!docs/ui-redesign/` followed by ignore lines for the local-only names above. This is a small housekeeping change made after P0's tasks and committed separately; it is the only edit outside P0's technical scope that D-UI-14 implies.
4. **Visual regression baselines are tests, not docs:** committed under `frontend/e2e/` with the specs, generated on CI only, budget about 36 PNGs; every change is reviewed in the diff like code (D-UI-21).
5. **Evidence per phase** stays local. The committed record of a phase is the updated plan status ("done") and the commit.
6. **Skills (D-UI-13 restored on 2026-12-02, P0-R).** On 2026-12-01 this item recorded an owner instruction to track `CLAUDE.md`, `.claude/agents/`, `.claude/skills/` and `skills-lock.json`, and commits `1ec4080` and `62e7513` did so. Why they were tracked despite D-UI-13: the earlier session acted on that recorded instruction; no `.gitignore` line covered `.claude/skills/`, so nothing stopped it. At G-P0 the owner stated that the approved policy was project-local and uncommitted, so the 2026-12-01 note is treated as withdrawn. Now:
   - The five third-party skills (`design-taste-frontend`, `hallmark`, `impeccable`, `unslop`, `web-design-guidelines`) and `skills-lock.json` are untracked and ignored; the local copies are kept. The project's own skills (`financial-invariants`, `verify-change`), the five agents and `CLAUDE.md` stay tracked.
   - `.claude/settings.json` (tracked) denies the Skill tool for `design-taste-frontend`, whose frontmatter declares a `Stop` hook that runs its `gate.mjs`. No skill hook is run, and no skill script or binary is run, without review.
   - Removing the files in a new commit does not remove them from history. They are in the commits already pushed (about 2,300 files and 40 MiB). Licence status of each skill (the inventory is local, in the P0-R evidence): `hallmark` MIT with a LICENSE file; `design-taste-frontend`, `impeccable` and `web-design-guidelines` no licence text; `unslop` declares MIT in its SKILL.md but ships no licence text; `design-taste-frontend` also bundles photographs under the Unsplash licence and CC BY-SA terms, which need credit, and `hallmark` ships 50 JPGs of unknown origin. Whether that needs history remediation depends on who can see the remote, which is not known here. No history was rewritten and nothing was contacted; this is the owner's decision.
   - Private data: the three `unslop` `.pyc` files hold the local Windows profile path. They are git-ignored by unslop's own `.gitignore` and were never tracked, so the path is not in history.

## 8. Change log

| Date | Change |
|---|---|
| 2026-11-30 | First planning set; 13 decisions proposed |
| 2026-12-01 | Task breakdown and model routing drafted (planning only); D-OPS-1 to D-OPS-5 opened |
| 2026-12-01 | D-UI-1 to D-UI-13 decided (above). Plan re-phased, estimate revised, light theme removed, Playwright and axe-core brought forward to V0. The local `CLAUDE.md` and project memory updated (neither is tracked by git). D-UI-14 to D-UI-21 opened |
| 2026-12-01 | Recorded instruction: `CLAUDE.md`, `.claude/agents/`, `.claude/skills/` and `skills-lock.json` are tracked (superseded D-UI-13); two local commits |
| 2026-12-02 | G-P0 remediation (P0-R): D-UI-13 restored, third-party skills untracked (section 7, item 6). The branch `ui/p0-baseline` was found on the remote with no recorded approval to push it (its remote-tracking ref was updated by a push at 09:11 and again at 10:02 local time); who pushed it is **unconfirmed** and no push is assumed to be approved |
| 2026-12-01 | Second round: D-OPS-1 to D-OPS-5, D-UI-5 (confirmed), D-UI-14, D-UI-16, D-UI-18, D-UI-20, D-UI-21 approved; D-UI-15, D-UI-17, D-UI-19 deferred; Opus review removed from P3-12, P3-18, P3-22 and P1-09; five agents created and smoke-tested; P0 authorised |
