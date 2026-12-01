# Design system

Revised 2026-12-01 for decisions D-UI-1 to D-UI-13 ([decisions.md](decisions.md) wins on any conflict). **Dark-only** (D-UI-3): there is no light theme, no theme toggle and no light-theme testing in this upgrade; the token structure only has to *allow* another theme later. Specified for the approved direction (C with A's data rules and B's phone patterns, see [design-directions.md](design-directions.md#8-recommendation-c-with-as-data-rules-and-bs-phone-patterns)). Rules are marked **mandatory** (a gate) or **advisory** (a preference that may be overridden with a one-line reason), as defined in [decisions.md](decisions.md#6-mandatory-requirements-and-advisory-preferences). Where this file shows a hex value it is from the prototypes and was contrast-checked (numbers in design-directions section 4); everything else is a rule to be tested in [acceptance-criteria.md](acceptance-criteria.md).

How the code stands today: one token block in `frontend/src/styles.scss` (76 custom properties, `--ft-*`), **no hex literal in any component stylesheet** (MEASURED: grep of `src/app` finds none), global element styles for `button`, `input`, `select`, `.field`, `.state`, `.skeleton` in `styles/_controls.scss`, a custom dropdown in `styles/_dropdown.scss`, and a hand-made `app-icon` (26 glyphs, 2.9 KB). That is a good base: the discipline is there, the tiers are not.

## 1. Token architecture

Two tiers now, a third only when needed. All are CSS custom properties on `:root`, prefix `--ft-` kept so existing components keep working during migration.

| Tier | Meaning | Example | Who may use it |
|---|---|---|---|
| **Primitive** | a raw value, no meaning | `--ft-p-neutral-900`, `--ft-p-gold-400`, `--ft-p-space-4` | only the semantic layer |
| **Semantic** | a job | `--ft-surface-1`, `--ft-text-2`, `--ft-action`, `--ft-pos` | components and pages |
| **Component** (introduced only when a component needs a per-instance override; none up front) | a per-component override | `--ft-row-min-height` | that component only |

Rules:

1. A component never reads a primitive. A page never invents a colour.
2. **Dark only** (D-UI-3). `:root` defines the dark semantic tokens and `color-scheme: dark` (already set today) so native controls and scrollbars follow. A theme is a *selection of primitives into semantic tokens*; a later theme would be one more block of that mapping. No `data-theme` attribute, `prefers-color-scheme` branch, toggle or stored preference is built or tested now.
3. **Surfaces step lighter** by about 3% L per elevation; shadows are off except on overlays; the accent keeps enough lightness for 4.5:1 on every surface it sits on.
4. Colours are authored in OKLCH where tooling allows and committed as hex; a small script (kept in `frontend/scripts/` or the dataviz validator) checks each pair listed in section 9.
5. **Aliases for migration:** the current names (`--ft-ground`, `--ft-card`, `--ft-raised`, `--ft-selected`, `--ft-border`, `--ft-control`, `--ft-text`, `--ft-text-2`, `--ft-muted`, `--ft-accent*`, `--ft-income`, `--ft-expense`, `--ft-warn`, `--ft-pill-*`, `--ft-cat-*`, `--ft-kind-*`) become aliases of the new semantics until the last component is moved; then they are deleted in one commit.

### 1.1 Semantic tokens (dark)

| Token | Dark | Replaces |
|---|---|---|
| `--ft-surface-canvas` | `#0A0B0D` | `--ft-ground`, `--ft-sidebar` |
| `--ft-surface-1` | `#121316` | `--ft-card` |
| `--ft-surface-2` | `#1A1C20` | `--ft-raised` |
| `--ft-surface-3` | `#23262B` | `--ft-selected` |
| `--ft-line` | `#2B2E34` | `--ft-border` (decorative only) |
| `--ft-edge` | `#767B84` | `--ft-control` (UI boundary, at least 3:1) |
| `--ft-text-1` | `#F3F1EC` | `--ft-text` |
| `--ft-text-2` | `#C2BEB5` | `--ft-text-2` |
| `--ft-text-3` | `#9A968D` | `--ft-muted` (at least 4.5:1 on every surface it sits on) |
| `--ft-placeholder` | `#9A968D` | none today (fixes 4.35 and 3.74) |
| `--ft-action` / `-hover` / `-on` | `#F2B84B` / `#DDA23A` / `#1A1405` | `--ft-accent`, `--ft-accent-hover`, `--ft-on-accent` |
| `--ft-action-tint` / `-edge` | `#2A2212` / `#5C4720` | `--ft-accent-tint`, `-edge` |
| `--ft-pos` | `#5FD38D` | `--ft-income`, `--ft-healthy` |
| `--ft-neg` | `#FF7A7D` | `--ft-expense` |
| `--ft-warn` | `#F59E5B` | `--ft-warn` |
| `--ft-focus` | `#F3F1EC` | the 2px ring colour |

A contrast table for every text-on-surface pair is part of the acceptance criteria (section 9). The values above are the prototype's, contrast-checked as text pairs in [design-directions.md](design-directions.md#43-c-premium-financial-workspace); they are not yet screened state by state in a built screen.

### 1.2 What carries meaning

| Meaning | Token | Rule |
|---|---|---|
| Brand, primary action, current period | `--ft-action` | nothing else, ever |
| Money in | `--ft-pos` | always with a sign or the word "in" |
| Money out | `--ft-text-1` (ink) | spends are **not red**; red is for errors and "missed" |
| Needs your decision | `--ft-warn` | with the word, not colour alone |
| No statement / unknown | `--ft-text-3` hatch | with a legend |
| Kinds of figure (spend, income, invest) | `--ft-kind-*` | three separate steps; **not** categorical slots and not status colours; validated with the dataviz checker at implementation |

Known prototype deviation: Direction C's income-use bar fills "Spent" with the gold accent, which breaks the "gold is brand only" rule (advisory, but kept because gold doubles as the primary action). The real implementation uses `--ft-kind-spend`.

## 2. Typography

**Faces (D-UI-11).** IBM Plex Sans (kept; static 400, 500, 600) and Plex Mono for IDs and narrations only, bundled locally. The variable-font option is **not approved** and is dropped. Whether the static fonts already include the subset that holds ₹ (U+20B9, in latin-ext for the variable fonts) is **not verified** for the static files (`angular.json` lists the `400.css` bundles, which import their subsets); P2 checks it by rendering ₹ in the built app.

**A display serif for headline figures and titles is an evaluation, not a decision.** It must pass four tests before adoption, in this order: (1) lining numerals; (2) tabular figures (`font-variant-numeric: lining-nums tabular-nums`) so a column of hero figures aligns; (3) a ₹ glyph in the same face (not a fallback glyph); (4) responsive rendering: `₹1,35,000.00` at the hero size fits a 320px screen without overflow, at the 38px mobile size. It must be licensed for local bundling (an open licence such as OFL), served from the app's own files, and add a measured, small number of kilobytes. **No face is chosen yet and none has been verified.** The prototype's Georgia stand-in fails tests 1 and 2 and is not a candidate. If nothing passes, headline figures stay in Plex Sans and the identity relies on gold, spacing and tracked labels.

**Roles and scale** (ratio 1.125 to 1.2, rem-based, no `clamp()` on money):

| Role | Size / line | Weight | Use |
|---|---|---|---|
| `hero` | 56 / 64 (38 / 46 under 480px) | serif 400 or Plex 600 | the one headline figure per page |
| `title` | 28 / 36 | 600 | page title |
| `figure` | 28 / 36 | 500 | stat tiles |
| `section` | 17 / 24 | 600 | card heads |
| `body` | 15 / 22 | 400 | default |
| `label` | 13 / 18 | 500 | field labels, column heads, chips |
| `small` | 12 / 16 | 400 | meta, never the only carrier of meaning |
| `mono` | 13 / 18 | 400 | IDs, raw narration |

Rules: sentence case for charts, navigation, buttons, forms, tables and transaction content. **Tracked uppercase** is kept selectively (D-UI-10) and **only** for short brand labels (the wordmark line), hero metric labels (the label above the headline figure) and selected section identifiers; at most 3 words, 12px or larger, text contrast unchanged. Any other tracked caps is a defect (mandatory). `font-variant-numeric: tabular-nums` on the body; every amount uses the `amount` primitive. `text-wrap: balance` on headings, `pretty` on prose. Measure 45 to 75ch for prose; tables and amounts are exempt. Nothing under 12px (mandatory); text that carries meaning is 13px or more (advisory, the transaction row floor is in the criteria).

## 3. Spacing, radius, elevation

- **Space** (4px base): 2, 4, 8, 12, 16, 20, 24, 32, 40, 48, 64. Group by proximity: more space above a heading than below.
- **Radius**: 6 (chips inside tables), 10 (controls), 14 (cards), 999 (pills). One radius per nesting level, concentric.
- **Elevation**: 0 canvas, 1 card, 2 hover or raised, 3 selected. **Shadow only on overlays** (menu, dialog, sheet, floating bar): `0 16px 48px rgb(0 0 0 / .5)`.
- **Borders**: hairline `--ft-line` for separation; `--ft-edge` (at least 3:1) for anything that must be seen as a control.
- **Avoid a card inside a card** (advisory). A hairline, a tinted well or whitespace usually groups better; nesting is allowed where it is the clearest structure (an inspector inside a page card, for example).

## 4. Chart palettes

**Categorical (validated on the dark surfaces)**, fixed slot order, never cycled:

| Slot | Dark |
|---|---|
| 1 blue | `#338ced` |
| 2 orange | `#e76624` |
| 3 aqua | `#00a888` |
| 4 yellow | `#d28e05` |
| 5 magenta | `#e24d8b` |
| 6 violet | `#9887ef` |
| Other | `#767B84` |

Validated by `validate_palette.py` against the three dark surfaces: every check passes (worst adjacent colour-vision ΔE 11.1). The current `--ft-cat-*` set **fails** (adjacent ΔE 3.9) and is retired. The light values from the first draft are dropped with the light theme (D-UI-3); they remain in design-directions as a record.

Rules:

1. **Colour follows the entity, and nothing is stored.** A category's slot comes from a **table in the frontend** keyed by the category's existing `key` (the stable text already on every transaction and in `backend/categories.yaml`). It is not derived from rank, not hashed, not stored on the category and needs **no API or database change**. A filter or a different period never repaints a category. A key that is not in the table (a category the owner added, an unknown key, uncategorised) takes **Other** and its label; no hue is ever generated. Colour is a grouping aid only: every mark also has a label and a value (mandatory), so a shared hue never hides which category it is.

   The table groups the shipped *expense* categories into six families, so one hue means one kind of spending (proposal, **D-UI-19**, approved or edited at the Dashboard mockup):

   | Slot | Family | Category keys |
   |---|---|---|
   | 1 blue | Home and bills | `rent`, `bills_utilities`, `home_services`, `loan_emi`, `insurance` |
   | 2 orange | Food | `groceries`, `food_dining` |
   | 3 aqua | Getting around | `transport`, `travel` |
   | 4 yellow | Shopping and leisure | `shopping`, `entertainment`, `personal_care`, `gifts_donations`, `apps_software` |
   | 5 magenta | Health and learning | `health`, `education`, `exam_fees` |
   | 6 violet | Money and official | `government_taxes`, `bank_charges`, `tax_tds`, `professional_services`, `fund_transfers` |
   | Other | everything else | any other or unknown key |

   Income, transfer and investment categories are never in a spend ranking, so they take no slot; they use the `--ft-kind-*` tokens. A small script compares the table with the `key:` lines of `backend/categories.yaml` and lists any shipped expense key that has no family, so drift is visible (an unmapped key is harmless: it shows as Other). Families are a design choice: if the owner prefers one hue per category for the six largest and Other for the rest, the table changes and nothing else does.
2. **Series** use the same slots; a single series uses the accent or neutral.
3. **Sequential** is one hue, light to dark (for calendar heat or coverage), not used for categories.
4. **Status** (good, warning, serious, critical) is separate and always has an icon and a word.
5. **Bars**: past months use one neutral at 3:1 or better against the card (dark `#767B84` is 4.37:1 on `#121316`) and the current month uses the accent. The prototype's first neutral, `#4B4F57` (2.26:1), failed this rule and was corrected. Bars have a 4px rounded data end on the top only, a 2px surface gap between segments in a stack; zero baseline; 24px or thinner where it does not hurt tapping. The average is a dashed line **behind** the labels, which carry a surface halo.
6. **Labels**: by default label the latest and the highest only (advisory); label every bar when all labels fit at 12px or more without colliding. Labels never overlap (mandatory). Direct-label up to four series and include a legend for two or more; text wears text tokens, never the series colour.
7. **Hit areas** are larger than marks; tooltips open on hover and on focus; every chart has a data table behind a "Table" disclosure (the app already has one on Spends history).
8. **Size from the container; text never scales (mandatory, R-2).** A chart measures its container with a `ResizeObserver` (or reads the width the layout gives it) and draws geometry in real CSS pixels: the SVG's `width` equals the container's width, its `viewBox` is `0 0 width height` (1 unit is 1px), and text is set in `px` or `rem`, never in `viewBox` units. Only marks and gaps are computed from the width; the label font size is fixed. At narrow widths the chart changes what it shows (fewer ticks, labels dropped by priority, the latest and highest kept, a rotated or abbreviated month name never smaller than 12px) instead of shrinking. A pure function `layout(width, data) -> geometry` is unit-tested, so the rule is checkable without a browser; the Playwright layout check also reads the rendered font size of every text node at 320 and requires 11px or more. The prototypes scale text with the `viewBox`, which would render a 12px label at roughly half size at 320px (derived from the layout, not measured), so they are not evidence of chart legibility.
9. **Reduced motion**: no entrance animation on charts.
10. **Forced-colors** (P6): marks fall back to `CanvasText` and hatch fills so categories stay separable; a texture option exists for the 45° hatch used on "no statement" and "left over".
11. **Donut**: replaced (D-UI-9). Category share is **ranked horizontal bars** (name, bar, share, amount, one row per category, sorted by amount); **income allocation** (spent, invested, left over) is one **stacked bar** with a labelled legend. Both are lists first: each row or segment is text a screen reader reads, and the bar is decoration.

## 5. Components

### 5.1 State matrix (every interactive primitive implements all rows)

| State | Rule |
|---|---|
| default | edge at least 3:1 where a boundary is the cue |
| hover | background step +1 or border to `--ft-edge`; **every variant**, including ghost and quiet (the audit's "ghost shows no change" is to be re-tested per variant) |
| focus-visible | 2px `--ft-focus` ring, 2px offset, never animated, never clipped by a scroll parent |
| active | 1px translate, no scale |
| disabled | 60% opacity **plus** `aria-disabled` where focusability is wanted; never the only explanation for why |
| loading | label stays, spinner replaced by text such as "Working…", width fixed, double-submit blocked |
| error | red edge **plus** icon plus message wired by `aria-describedby`; `aria-invalid` |
| selected / on | not colour alone (check, fill) and the right attribute for the role: `aria-pressed` on a toggle button, `aria-current` on the open row or page, `aria-selected` only on elements whose role supports it (option, tab, row in a grid) |

### 5.2 Buttons and controls

Sizes: **control 40px** desktop, **44px on `pointer: coarse`** (and `--ft-touch-min: 44px`); two button sizes maximum (default, compact 32 for in-row actions with a 44 hit area). One filled primary per view is the default (advisory; a dialog with Confirm and a page action may both be filled when they do different jobs); variants `primary`, `secondary` (edge), `quiet` (no border until hover), `danger`. Chips are toggles with `aria-pressed`; a chip count is a badge. Inputs match their adjacent button's height. Placeholders use `--ft-placeholder`, end with `…` and give an example. Native `select` stays for short lists; the custom dropdown (`dropdown.ts`) is retained for searchable lists and rebuilt on top of `@angular/aria` primitives only if the spike in [frontend-architecture.md](frontend-architecture.md#5-libraries-and-dependency-measurement) shows a net gain.

Forms: visible labels; correct `type`, `autocomplete`, `inputmode`; paste never blocked; validation shows **every** failing field with `aria-invalid` and `aria-describedby`, focuses the first one; "unsaved changes" warning on dialogs with edits.

### 5.3 Cards and surfaces

`card` (surface-1, hairline, radius 14, padding 20/22), `well` (surface-2, no border) for grouped content inside a card, `stat` (label, figure, delta with sign and word, optional sparkline), `callout` (**replaces all nine side-tab borders**): full 1px border in the state colour at low contrast, an icon, a title and body, tinted background. Cards are not clickable as a whole unless they are a link; a clickable row is a real `<button>` or `<a>`.

### 5.4 Tables and transaction lists

- **Tables** (rules history, jobs, accounts): sentence-case heads that never wrap, horizontal hairlines, no outer border, sticky head when the page scrolls, numeric columns right-aligned with tabular figures, the row name and the action stay visible on a phone, other columns hide by priority or move into a second line.
- **Transaction list**: one component with two layouts chosen by **container width**: at 640px or more, a 4-column table (payee with avatar, category, account with mode, amount); below, two lines (payee and amount; category and account). Amount is `white-space: nowrap` and is never narrower than its content. Rows are `<button>` in a list, with the open row marked `aria-current="true"`. Flags are a pill with a word. Rows left out of totals say so in words. A day header per date, sticky.
- Virtualise (`@angular/cdk/scrolling`, already a dependency) only if a measurement on 5,000+ rows justifies it; page size stays in the service today.

### 5.5 Dialogs, sheets and notifications

- Dialog and sheet are one `dialog-frame` with two presentations: centred dialog at 640px or wider, **bottom sheet** below. `overscroll-behavior: contain`, focus trap, Escape closes unless there is unsaved input, focus returns to the opener, `aria-modal`, a labelled title.
- A modal is the last resort: prefer inline edit and Undo. Destructive actions confirm and name what will happen ("Erase all data on this computer").
- **Snackbar** `role="status"` (errors `role="alert"`), 6 seconds for info, until dismissed for errors, one Undo action when the action is reversible; stacks one at a time. The existing `snackbar.ts` is kept.
- **Inspector** (recommended direction): a pane at 1180px or wider, a dialog between 760 and 1180, a sheet below.
- **Command menu** (`Ctrl K`): a dialog with an input, a list, results by group (Go to, Payees, Actions), arrow keys, Enter, Escape. Built on the same dialog frame.

### 5.6 Navigation

Rail 64px (icons with `aria-label`, tooltips on focus too, badges as text in the accessible name), a top bar with a command button (the full command menu arrives in P5), and a bottom bar under 760 with **four** items (Overview, Transactions, Rules or Review, More) and a More sheet for the rest, so the bar stays at five or fewer destinations at once (advisory). The bottom bar is a `<nav>` of links, **not** an ARIA tablist. The skip link stays first in tab order. Current page `aria-current="page"`. The API status ("Local only · API ok") moves into the More sheet and stays in the rail footer.

### 5.7 Loading, empty and error states

Four states per region, owned by one `state-panel` plus `skeleton`:

| State | Rule |
|---|---|
| **Loading** | a skeleton of the real layout (KPI tiles, rows, chart frame) to prevent layout shift; `aria-busy`; no spinner-only states; honest text after 3 seconds |
| **Empty** | what is empty, why, and **one** primary action; a ghosted version of the real layout rather than a black void |
| **Error** | what failed, the code the API gave in words, Retry; the page still shows what it had |
| **Offline** | the existing API-offline banner, with Retry |

Empty-state rule from the audit: on first run the dashboard card carries the one primary button; the header "Import statement" hides while there is no data.

### 5.8 Money, amounts and dates

- One `amount` component and one formatter (`formatInr`, kept): integer paise in, string out, Intl groups whole rupees only; `en-IN` grouping; `−` U+2212 for debits; `+` for credits where the sign helps. **`whole`** (drop `.00` on **exact** rupees only; never round) is used on summary figures (D-UI-5): the hero figure, stat tiles, chart value labels and Dashboard category totals. Two decimals everywhere else: transaction lists, the inspector, account balances, import check figures, recurring amounts and rule previews. `₹11,284.50` stays `₹11,284.50` in every view. Never round, truncate, abbreviate or shrink an amount to fit; if a tile is too narrow it wraps below its label or stacks to one column.
- Dates stay ISO text; the existing `shared/date.ts` formats them. No `Date` or UTC round trip.
- Cr/Dr mark and mode (`UPI`, `NEFT`) are separate tokens in mono, secondary.

### 5.9 ARIA and keyboard patterns

Each interactive component names the pattern it follows (WAI-ARIA Authoring Practices Guide) and the **testable** behaviour. A spec per component asserts roles, names, states and keys in jsdom; the Playwright accessibility run (axe-core) catches invalid ARIA. **These were checked against the APG and the ARIA specification from my knowledge of them, not by testing in a screen reader**; the NVDA pass in P6 is the empirical check. Two statements in the first draft were wrong and are corrected: a `<button>` cannot carry `aria-selected` (use `aria-current`), and the bottom bar is navigation, not tabs.

| Component | Pattern and roles | Keyboard | Notes and traps |
|---|---|---|---|
| **Dialog, bottom sheet, inspector as dialog** | Modal dialog: `role="dialog"`, `aria-modal="true"`, `aria-labelledby` the title; the CDK dialog already traps focus | Tab and Shift+Tab cycle; **Esc** closes unless there is unsaved input (then it asks); focus returns to the opener | A sheet is the same dialog, positioned at the bottom. The inspector is a dialog only at 760 to 1180px; at 1180px and up it is a pane (next row). Resizing across a breakpoint while open must not drop focus |
| **Inspector pane** (1180px and up) | A labelled region: `<aside aria-labelledby>` or `role="region"` | normal Tab order after the list; **Esc** moves focus back to the list row | Not a dialog and not modal; does not trap focus |
| **Transaction list** | A `<ul>` of `<button>` rows (or links); the open row has `aria-current="true"`. **Not** `role="listbox"` (rows hold interactive content) and not `role="grid"` | Tab through rows by default; Enter and Space open; J, K and arrow keys move focus as an enhancement | A page of 100 tab stops is slow: the NVDA pass decides whether a single tab stop with roving focus is needed. Single-key shortcuts follow D-UI-16 |
| **Filter chips** | Toggle buttons: `<button aria-pressed>` inside a `role="group"` with a label. **Not** tabs | Tab, Space or Enter | A chip with a count puts the count in the accessible name ("Review, 24") |
| **Tabs** (Dashboard Spends, Income, Invested; Transfers sections) | Tabs pattern: `role="tablist"`, `tab`, `tabpanel`, `aria-selected`, `aria-controls`, roving `tabindex` | Left and Right (Up and Down if vertical), Home and End; automatic activation only when the panel is cheap, otherwise manual | The Dashboard's tabs already do this; keep the spec |
| **Bottom bar and rail** | `<nav aria-label>` containing links; the current page has `aria-current="page"`; **More** is a button with `aria-expanded` and `aria-haspopup="dialog"` that opens the sheet | Tab, Enter | Badges are text in the accessible name |
| **Select, searchable dropdown** | Select-only combobox or listbox pattern; the existing `dropdown.ts` hides the native select | Up, Down, Home, End, type-ahead, Enter, Esc (Esc closes the list, not the dialog) | The existing behaviour is the reference; do not regress it. `@angular/aria` replaces it only if the spike shows a net gain |
| **Command menu** (P5) | A modal dialog containing the combobox pattern: input `role="combobox"` with `aria-expanded`, `aria-controls` and `aria-activedescendant`; the list is `role="listbox"` of `role="option"`, with a `role="group"` and a label per section | Type to filter; Up and Down move the active option **without moving DOM focus**; Enter runs it; Esc closes; **Ctrl K** opens | Options are text only (no nested buttons). The result count is announced in an `aria-live="polite"` region |
| **Disclosure** (rule ID, score breakdown, Table under a chart) | A `<button aria-expanded aria-controls>` toggling a region; `<details>` is acceptable | Enter, Space | |
| **Stepper** (import) | `<ol>` with `aria-current="step"` on the current item; steps are text | n/a | A progress indicator, not tabs |
| **Tooltip and info popover** | A tooltip is `role="tooltip"` referenced by `aria-describedby`, opens on hover **and** focus, dismissible with Esc, stays while hovered (WCAG 1.4.13). An info popover that holds content is a disclosure or a non-modal dialog | Esc | Never hover-only; never the only place a value appears |
| **Charts** | The chart has `role="img"` and an `aria-label` that summarises it, **or** its data is a list or table in the accessibility tree with the graphic `aria-hidden`; a "Table" disclosure holds the full data. Interactive marks, if any, are focusable buttons with names | Tab to the marks; Enter selects | Never `role="img"` and focusable children together (children of `img` are presentational) |
| **Ranked bars, stacked bar** | An ordered list (`<ol>`) where each row's text carries name, share and amount; the bar element is `aria-hidden`. The stacked bar has a legend list with the same text | n/a | Colour is never the only carrier |
| **Snackbar** | `role="status"` (polite); errors `role="alert"`; an Undo is a real button | Reachable by Tab; not removed while focused | The region exists before content is added |
| **Progress, OCR and job bars** | `role="progressbar"` with `aria-valuenow`, `aria-valuemin`, `aria-valuemax` **only when determinate**; otherwise a text label | n/a | Never invent a percentage |
| **Skeleton, loading** | The region has `aria-busy="true"`; skeleton shapes are `aria-hidden`; a visually hidden "Loading transactions" status text | n/a | |
| **Form errors** | `aria-invalid="true"`, error text linked by `aria-describedby`, a summary `role="alert"` for several errors, focus to the first | n/a | |
| **Skip link, route change** | Skip link first in tab order; on route change focus moves to `main` (`tabindex="-1"`), as today | n/a | |

**Keyboard shortcuts (D-UI-16).** Single-character shortcuts (J, K, C, `/`, `g` then a letter) fail WCAG 2.1.4 (Character Key Shortcuts, level A) unless they can be turned off, remapped, or are active only while the component has focus. The plan makes them active only while the list or inspector has focus, with a Settings switch; `Ctrl K` has a modifier and is exempt. They never fire inside inputs, selects, textareas or `contenteditable`, and are listed in a help dialog.

## 6. Breakpoints and container queries

Viewport queries are for the **shell only**; everything inside the main area responds to **its own container**. The app today uses eight different viewport widths (900, 800, 760, 720, 640, 600, 1100, 1060); consolidate to three SCSS variables (CSS variables cannot be used in media queries):

| Name | Width | Shell effect |
|---|---|---|
| `$bp-phone` | 480px | single-column tiles, hero 38px |
| `$bp-tablet` | 760px | bottom tab bar below; rail above; dialogs become sheets below |
| `$bp-desktop` | 1180px | inspector pane above; list full width below |

Component container thresholds (`container-type: inline-size`): transaction list 640, stat grid 480 and 720, dashboard two-up 760, rule card 560, import card 560. Test widths: 320, 360, 390, 414, 768, 820, 1024, 1280, 1440, 1920. Main content is capped at 1280px so very wide screens do not stretch prose, cards or a table (advisory); the Transactions workspace (list plus inspector) may use up to 1600px.

Every flex or grid child that holds text gets `min-width: 0`; no page-level `overflow-x`; the Playwright layout check ([plan section 5](implementation-plan.md#5-testing-and-ci-changes)) fails the build on `scrollWidth > clientWidth` (mandatory).

## 7. Accessibility and motion

- Text 4.5:1, large text and UI edges 3:1, focus ring 3:1 against both what it sits on and what it surrounds (mandatory, dark only).
- Meaning is never colour-only (sign, word, icon, hatch).
- Touch: WCAG 2.2 AA (2.5.8) requires 24px or spacing; the design target is 44px on coarse pointers for primary controls; at least 8px between adjacent targets in dense rows; in-row actions are at least 32px with a 44px hit area.
- Keyboard: every action reachable without a pointer; visible focus; roving tabindex in lists, menus and tabs (the spike with `@angular/aria` decides who owns this); shortcuts never fire inside inputs and are listed in a help dialog.
- `prefers-reduced-motion`: replace the global `animation-duration: 0.001ms !important` with per-property rules. Keep opacity changes of 100 to 150ms (they carry feedback), remove translate and scale, no chart entrance, no auto-playing anything. `prefers-contrast: more` increases `--ft-line` and `--ft-edge`; `forced-colors: active` maps surfaces to `Canvas`, text to `CanvasText`, focus to `Highlight` (both in P6, best effort).
- Motion durations: 100 to 150ms feedback, 150 to 250ms state change, 250 to 300ms overlay; exits faster than entrances; only `transform` and `opacity` animate; never `transition: all`.
- Global: `touch-action: manipulation`, `overscroll-behavior: contain` on overlays, `color-scheme: dark`, a dark `theme-color` meta, `text-wrap`.

## 8. Icons and microcopy

Keep the hand-made `app-icon` (no dependency, no network). Extend it from 26 to about 40 glyphs on a single stroke weight; a family such as Lucide (ISC) via `@ng-icons` costs 423 B gzip for three icons (MEASURED by the library research), so adopting a pack is cheap but is not needed until the set outgrows hand-drawing ([frontend-architecture.md](frontend-architecture.md#5-libraries-and-dependency-measurement)). Microcopy stays plain and specific; the app's copy already passed a slop scanner (audit), so the work is to keep it that way. Technical IDs (`credit_card_payment`) are hidden behind a disclosure.

## 9. Required contrast pairs

Checked by script (dark only) for each surface the text can sit on (canvas, surface-1, surface-2, surface-3): `text-1`, `text-2`, `text-3`, `placeholder`, `action` as text, `action-on` on `action`, `pos`, `neg`, `warn`, focus ring on each surface, `edge` on each surface (3:1), chart bar neutral (3:1), the six categorical slots (3:1), and every pill (ink on tint). Output is a table printed by `npm run check:contrast` (V0) and re-run in CI.

## 10. Not in scope here

Illustration, marketing pages, a logo redraw beyond the tile, a light theme (D-UI-3) and any change to what is calculated or stored. Those are separate decisions.
