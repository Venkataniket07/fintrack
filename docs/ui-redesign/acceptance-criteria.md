# Acceptance criteria and quality gates

Revised 2026-12-01 for D-UI-1 to D-UI-13 ([decisions.md](decisions.md) wins on any conflict). Planning only. Every criterion is written so a script, a spec or a named reviewer can say pass or fail. **Dark only** (D-UI-3): nothing below is checked in a light theme. Phases and gates are in [implementation-plan.md](implementation-plan.md); tokens in [design-system.md](design-system.md).

## 1. How to use this

- A phase is **done** when every applicable criterion passes and the [section 8](#8-phase-gate) gate holds. Evidence is the test output and a short note in the commit or plan status; no evidence report is required.
- **Scripted checks outrank judgement.** Subjective design quality is reviewed by eye and never scored ([section 8](#8-phase-gate)).
- Evidence must come from a **scratch server and invented data**. The real database and real app are never used.
- A criterion that cannot be checked in the current tooling says so and names what is needed.
- **Mandatory and advisory criteria are different** ([decisions.md](decisions.md#6-mandatory-requirements-and-advisory-preferences)). A phase is blocked by a failing **mandatory** criterion. A failing **advisory** criterion (marked *advisory* below) is a review note: the reviewer records a one-line reason in the commit if it is overridden, and it never blocks a phase on its own.
- **Mandatory:** V-1, V-2, V-3, V-4, V-6; T-1, T-2, T-5, T-6, T-7; C-1, C-2, C-3, C-4, C-5, C-7, C-10; K-1 to K-8, K-10 to K-12; S-1 to S-4; F-1 to F-9; R-1, R-2, R-3 (collision part), R-4 to R-6; X-4 to X-8. **Advisory:** V-5 (content cap), T-3 (type sizes above the 12px floor), T-4 timing, C-8 and C-9 (forced-colors, `prefers-contrast`, best effort in P6), K-9 (in-row action size), S-5 beyond the stylesheet check, R-3 (the "latest and highest only" label policy), and every item in the design-skill rubrics (one filled primary, no card in a card, tab-bar count, tracked-caps style beyond the D-UI-10 roles).

## 2. Viewports and horizontal overflow

| ID | Criterion | How checked |
|---|---|---|
| V-1 | For every route, at each of **320, 390, 820 and 1440** CSS px (dark only): `document.documentElement.scrollWidth <= clientWidth`. *Amended 2026-12-07 (owner decision 2b): the standard set was ten widths; the spec had run these four since P1. Other widths (360, 414, 768, 1024, 1280, 1920) are added only for a breakpoint-specific defect, as a targeted check, not as a standing requirement.* | `layout.pw.ts` (Playwright) |
| V-2 | The same at **844×390** (phone landscape) for the three phone-first screens: Transactions, Rules, Dashboard | `layout.pw.ts` |
| V-3 | **200% text zoom** and **400% zoom at 1280 wide** (equals a 320px reflow) show no horizontal page scroll and no clipped controls (WCAG 1.4.4 and 1.4.10) | `layout.pw.ts` with a larger root font size and a 320px viewport (Playwright has no page-zoom call; a 400% zoom at 1280 equals a 320 CSS px viewport) |
| V-4 | No element inside `main` has `getBoundingClientRect().right` beyond the viewport, except inside an element that is intentionally scrollable and labelled (`role="region"` with `aria-label` and `tabindex="0"`) | `layout.pw.ts`; allow-list reviewed in the commit |
| V-5 | *Advisory.* Prose, cards and tables stay within a 1280px column at 1920; the Transactions workspace may use up to 1600px | `layout.pw.ts` |
| V-6 | **Today's known failures are named and fixed**: mobile Transactions columns, mobile Rules overflow (589 vs 390), dashboard toolbar at 820 (856 vs 820) | `KNOWN_DEFECTS` in `layout.pw.ts` is empty after P1 |

## 3. Transaction information at every width

| ID | Criterion | How checked |
|---|---|---|
| T-1 | An **amount is never clipped, ellipsised or shrunk**: for every amount element, `scrollWidth <= clientWidth` and computed `text-overflow` is not `ellipsis` | `layout.pw.ts` at all widths |
| T-2 | At 320 and 390 a row shows, without opening it: **payee, amount with sign, category, account**; payee may truncate with an accessible full name (`title` or a visually hidden full text), but not below **14 visible characters** where it exists | `layout.pw.ts` (measures visible text) plus a component spec |
| T-3 | *Advisory.* Row text sizes: payee 15px or more, secondary 13px or more, amount 15px or more. Nothing under 12px is **mandatory** (see C-1 and the typography rule) | computed-style check |
| T-4 | A day header precedes each date's rows; the list and day headers survive 5,000 rows without freezing: time to first render under 200ms for a 100-row page on the CI runner | spec plus timing log (informative) |
| T-5 | Left-out and flagged rows say so **in words** at every width | component spec |
| T-6 | A row is a single `<button>` (or a link), opens with Enter and Space, has a visible focus ring, and the open row is marked with a **ring and `aria-current="true"`**, never a side bar and never `aria-selected` (not valid on a button) | spec plus axe |
| T-7 | The dashboard dialog's use of the list matches the page's list at the same container width | container-width spec |

## 4. Contrast, colour and chart accessibility

| ID | Criterion | How checked |
|---|---|---|
| C-1 | Body, secondary, muted, label and placeholder text: **4.5:1** against every surface they appear on (canvas, surface-1, surface-2, surface-3) | contrast script over the token table |
| C-2 | Large text (24px or 19px bold) and UI boundaries (control edge, focus ring, chart marks): **3:1** | contrast script |
| C-3 | The focus ring is 3:1 against both its background and the element it surrounds | contrast script |
| C-4 | **Today's failures closed**: placeholder (4.35 on canvas, 3.74 on card), past-month bars (1.34, 2.24, 1.18) | P1 (`KNOWN_DEFECTS`, `check:contrast`) |
| C-5 | The categorical palette passes the dataviz validator for each dark surface (`validate_palette.py`, adjacent pairs): lightness band, chroma floor, colour-vision ΔE of 8 or more as the target (6 to 8 only with a secondary encoding), normal-vision ΔE of 15 or more | validator output saved |
| C-6 | *Removed with the light theme (D-UI-3).* | n/a |
| C-7 | **Meaning is never colour-only**: every status, flag, sign and chart series has a word, icon, sign or pattern | spec per component plus a grayscale screenshot review (judgement, capped) |
| C-8 | *Advisory, P6.* Under `forced-colors: active`, text, borders, focus and chart marks are visible and categories remain separable (hatch) | Playwright `forcedColors: 'active'` run, screenshot reviewed |
| C-9 | *Advisory, P6.* Under `prefers-contrast: more`, `--ft-line` and `--ft-edge` strengthen | Playwright emulation |
| C-10 | Category colour is stable and needs no stored value: a pure function maps a category `key` to a slot from the frontend table; the same key gets the same slot everywhere and in every period; a key not in the table, and uncategorised, get **Other** plus a label; no hue is generated; every mark also has a label and value | unit spec for the function; component spec; script listing shipped expense keys with no family |

## 5. Keyboard, focus and touch

| ID | Criterion | How checked |
|---|---|---|
| K-1 | Every action is reachable and operable by keyboard; tab order follows reading order; the skip link is first | CDP tab-walk script per route, compared with the DOM order |
| K-2 | A focus indicator (2px, 3:1) is visible on **every** focusable element, including the dropdown option and rows | script screenshots of each tab stop, plus a spec |
| K-3 | Dialogs and sheets: focus moves in, is trapped, Escape closes (unless unsaved input, then it asks), focus returns to the opener | spec per dialog |
| K-4 | Menus, listboxes and tabs use arrow keys; Home and End work; typeahead where there is a listbox | spec |
| K-5 | Single-key shortcuts (J, K, C, `/`) are active **only while the list or inspector has focus**, can be switched off in Settings (WCAG 2.1.4, level A), and never fire inside inputs, selects, textareas or contenteditable; `Ctrl K` opens the menu and never types a character; shortcuts are listed in a help dialog. No `R` shortcut exists unless D-UI-17 is approved | spec |
| K-6 | No keyboard trap outside dialogs | tab-walk script |
| K-7 | `aria-live` regions announce save, undo and error results once, politely (errors assertively) | spec |
| K-8 | Under `pointer: coarse` emulation, every **primary** control (buttons, chips, tabs, header icons, form fields) is **at least 44×44 CSS px** | layout check counts; target zero |
| K-9 | *Advisory:* in-row actions are at least 32px with a 44px hit area and at least 8px from the next target. **Mandatory:** WCAG 2.5.8 (24px target or spacing) always holds | `layout.pw.ts` |
| K-10 | A screen-reader pass (NVDA on Windows with Chrome) of Dashboard, Transactions, Rules, Import and Setup finds no unlabeled control and reads amounts with sign and currency | manual, notes saved (judgement), P6, by you |
| K-11 | **ARIA is valid.** axe-core reports zero violations of its ARIA rules on every route (allowed attributes and roles, valid values, required children and parents, names for dialogs, progressbars and tooltips); no `aria-selected` on a role that does not support it; each pattern in [design-system.md](design-system.md#59-aria-and-keyboard-patterns) has a spec for its roles, states and keys | `a11y.pw.ts` plus one spec per component |
| K-12 | **Keyboard patterns match the table in design-system 5.9**: dialog (trap, Esc, return), tabs (arrows, Home, End), dropdown and command menu (activedescendant, no focus move), disclosure, chips (`aria-pressed`), list rows (Enter and Space); tooltips open on focus and close with Esc | spec per component |

## 6. Component states, financial accuracy, responsive charts

### 6.1 Component states

| ID | Criterion | How checked |
|---|---|---|
| S-1 | Every `ui/` primitive has a spec for default, focus, disabled, loading, error and selected through attributes; hover and active are checked in the visual step | spec |
| S-2 | Every data region (list, chart, card) renders **loading, empty, error and full** states and each is tested | spec per region |
| S-3 | Loading shows a skeleton with the final dimensions; layout shift on load is **0.05 or less** (CLS) for Dashboard and Transactions | CDP `PerformanceObserver` layout-shift |
| S-4 | A disabled control exposes why (text or `aria-describedby`); a loading button is not double-submittable | spec |
| S-5 | Hover, focus, active are defined for **every** button variant, including quiet and ghost | stylesheet check plus the visual step |

### 6.2 Financial data accuracy

The redesign changes **how** figures are shown, never which or how many. These checks guard that.

| ID | Criterion | How checked |
|---|---|---|
| F-1 | Every displayed amount equals `formatInr(paise)` for the API value, byte for byte (sign, `₹`, lakh grouping, two decimals); on summary tiles only, exact-rupee amounts may drop `.00` and **no amount is rounded** | golden spec: render Dashboard, Transactions, Accounts, Recurring from a fixed invented API fixture and compare text |
| F-2 | The sum of displayed category amounts, income, invested and left-over reconcile with the displayed totals using the same integer paise (no float step) | spec |
| F-3 | Rows left out of totals (transfers, unknown category, excluded) are **visible and labelled** wherever they are listed, and the totals text still names them | spec on dashboard and list |
| F-4 | Debit, credit, Cr and Dr marks, and the minus sign (U+2212), are unchanged | spec |
| F-5 | A manual category is never shown as rule output; a suggestion is never styled as applied; no new path writes a category without the existing service | spec plus code search in the diff |
| F-6 | Dates are rendered from the stored ISO text with no `Date` or UTC round trip | spec (a date near midnight UTC renders the stored day) |
| F-7 | `dash-math.ts`, `inr.ts`, `money.ts`, `date.ts`, `period.ts`, `range.ts` and their specs are **unchanged** unless a separate functional step says so | diff check in review |
| F-8 | The full backend suite, `test_totals_invariant`, the rules parity test and the frontend suite are green and **not edited to pass** | CI |
| F-9 | No real statement, name, account number or amount appears in a fixture, screenshot, doc or commit | review plus a grep for known invented-data markers |

### 6.3 Responsive charts

| ID | Criterion | How checked |
|---|---|---|
| R-1 | A chart fits its container at 320: no horizontal overflow, no clipped label | `layout.pw.ts` |
| R-2 | **Chart text does not scale.** Rendered chart text is at least 11px (and 12px as designed) at 320 and at 1920; the SVG's `viewBox` equals its pixel size; no text is sized in `viewBox` units | pure `layout(width, data)` unit spec; `layout.pw.ts` reads each text node's rendered font size and bounding box |
| R-3 | Labels never collide (no overlapping text rectangles) (mandatory). By default only the latest and the highest are labelled; labelling every bar is allowed when all labels fit at 12px or more (advisory) | geometry check |
| R-4 | A data table, an `aria` summary and a title exist for every chart | spec |
| R-5 | Hover and focus open the same tooltip; hit areas are larger than the marks; no motion under reduced motion | spec |
| R-6 | Categories are ordered, a seventh folds into Other with a label | spec |

**Known issue in the prototypes**: their charts scale text with the SVG `viewBox`, so a 12px label renders at roughly half size on a 320px screen (derived from the layout, not measured). R-2 would fail them. The real implementation sizes charts from the container (design-system section 4, rule 8).

## 7. Visual regression and CI

| ID | Criterion | How checked |
|---|---|---|
| X-1 | Key screens (Dashboard, Transactions, Rules, Accounts, Import dialog, Recurring, Transfers, People, Jobs, Login, Setup, Settings) at **390, 820 and 1440**, from invented data and a frozen clock, match baselines within `maxDiffPixelRatio` 0.002 and `threshold` 0.2; animations disabled; dynamic text masked. Screens not being redesigned must not change | Playwright `toHaveScreenshot()` (approved, D-UI-4; from V0) |
| X-2 | Baselines are created and updated **only on CI (Ubuntu, Playwright's bundled Chromium)** by a manual run that uploads the PNGs; local runs skip the visual project; nothing commits automatically (D-UI-20, D-UI-21) | CI config |
| X-3 | *Removed:* Playwright is approved and in V0, so no geometry-snapshot fallback is built | n/a |
| X-4 | Existing checks stay green: `npm test`, `npm run build`, `npm run test:e2e`, the backend matrix on Windows and Ubuntu, pyright | CI |
| X-5 | New CI steps: Playwright (layout, axe, visual, smoke), `check:contrast`, the `no-literal-colour` spec (V0); the layering spec joins when `ui/` and `charts/` exist (P3) | CI |
| X-6 | **Bundle**: the initial JS stays under the 500 kB warning; no new `anyComponentStyle` warnings (raise a budget only with a written reason) | `npm run build` |
| X-7 | Dark mode is visually equal to the pre-redesign baseline until a screen is deliberately changed (P2) | baseline diff |
| X-8 | A failing CI run uploads screenshot, page text and log (as the smoke test does today) | CI |

## 8. Phase gate

No numerical UI scores, per-phase re-audits or minimum dimension scores (discontinued by the owner). A phase is complete when:

- the approved requirements are implemented;
- the relevant tests pass and the application builds;
- financial correctness is preserved;
- no material functional, accessibility or responsive regression is introduced;
- remaining limitations are noted briefly.

Subjective design quality is a manual visual review of screenshots from invented data, not a number. Final hardening in P6 still includes the owner's real-device round and screen-reader pass.

## 9. Per-screen checklist

Applied to every screen in P3 and P4 in addition to sections 2 to 7.

| Item | Pass when |
|---|---|
| Objective | the screen's single primary objective ([screen-redesign.md](screen-redesign.md)) is achievable in the stated number of steps with keyboard and with touch |
| Hierarchy | one focal element; one filled primary |
| States | loading, empty, error, full (and offline where the API is used) all rendered and tested |
| Widths | V-1 passes at the four standard widths (320, 390, 820, 1440), plus any targeted width the screen's own breakpoints need |
| Tokens | no literal colour or off-scale spacing |
| Primitives | only `ui/` primitives and shared components; no one-off button, chip or card |
| Accessibility | labelled controls, `aria-live` for async results, focus managed on open and close |
| Money | F-1 to F-4 pass for every amount on the screen |
| Docs | module README and CHANGELOG updated in the same commit |
| Evidence | screenshots (390, 820, 1440) |

Screen-specific:

| Screen | Extra criteria |
|---|---|
| Dashboard | hero figure matches the sum of the three kinds; the "24 rows need a look" count equals the review count on Transactions; coverage shows missing days by name |
| Transactions | list at 320 reads per T-2; filters survive reload via the URL; review count equals the Review chip |
| Rules | at 390 no sideways scroll; raw IDs hidden by default; "first match wins" and "never changes a manual category" visible; Run rules shows a preview before applying |
| Accounts | balance and coverage visible per account; the own-name question is the first item when pending |
| Import | every state in [screen-redesign.md](screen-redesign.md#5-statement-import-priority-5) has a test; Undo is reachable after success |
| Recurring | decisions never apply by themselves; Undo present; the breakdown is behind a disclosure |
| Transfers | a blocked state shows the checklist; confirm and reject by keyboard |
| People | merge needs an explicit confirm and Undo |
| Jobs | each state has a word and an icon; Cancel and Retry only where valid |
| Login and Setup | both errors shown together on Setup; paste is allowed; error text announced |
