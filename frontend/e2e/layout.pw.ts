import type { Page } from '@playwright/test';
import { expect, openRoute, test } from './fixtures';
import {
  HEIGHT,
  LANDSCAPE,
  LANDSCAPE_ROUTES,
  LOGIN_ROUTE,
  MIN_TARGET,
  PHONE_WIDTHS,
  ROOT_ROUTE,
  SHELL_ROUTES,
  SKIPPED_ROUTES,
  TOUCH_WIDTH,
  WIDTHS,
  probe,
  routeKey,
  routePaths,
  type AmountReport,
  type CellReport,
  type DocumentSizes,
  type OffenderReport,
  type ProbeJob,
  type RowsReport,
  type TargetReport,
} from './layout-helpers';

// Layout checks over every route at four widths against the seeded server. One test per check, route
// and width; the title is `[<check>] <route> @<width>`.

// Layout defects that exist today, keyed by test title. Each is skipped with `test.fixme` until the
// phase that fixes it; fixing one means deleting its line, so this list is the to-do list for P1.
const KNOWN_DEFECTS: Record<string, string> = {
  '[V-1] / @320': 'Dashboard overflows the viewport on phones.',
  '[V-1] / @820': 'Dashboard overflows the viewport on a tablet (856 px).',
  '[V-1] /dashboard @320': 'Dashboard overflows the viewport on phones.',
  '[V-1] /dashboard @820': 'Dashboard overflows the viewport on a tablet (856 px).',
  '[V-1] /rules @320': 'Rules table pushes the page to 589 px.',
  '[V-1] /rules @390': 'Rules table pushes the page to 589 px.',
  '[V-2] /dashboard @844x390': 'Dashboard overflows in phone landscape (856 px).',
  '[V-4] /dashboard @320': 'Dashboard toolbar and tables end beyond a 320 px viewport.',
  '[V-4] /dashboard @820': 'Two Dashboard elements end beyond an 820 px viewport.',
  '[V-4] /people @320': 'People table ends beyond the viewport.',
  '[V-4] /people @390': 'People table ends beyond the viewport.',
  '[V-4] /rules @320': 'Rules table ends beyond the viewport.',
  '[V-4] /rules @390': 'Rules table ends beyond the viewport.',
  '[V-4] /jobs @320': 'Jobs table ends beyond a 320 px viewport.',
  '[V-4] /jobs/schedules @320': 'Schedules table ends beyond the viewport.',
  '[V-4] /jobs/schedules @390': 'Schedules table ends beyond the viewport.',
  '[V-4] /dashboard @390':
    'Fails on CI (Linux) only; the detail was not captured. Look at the CI log when fixing.',
  '[T-1] /dashboard @320': 'KPI amounts are clipped.',
  '[T-1] /dashboard @390': 'A KPI amount is clipped.',
  '[T-1] /recurring @320': 'An amount in the month strip is clipped.',
  '[T-1] /transactions @320':
    'Fails on CI (Linux) only: an amount is clipped by 1 px (132 px box, 133 px of text).',
  '[T-1] /transactions @390': 'Fails on CI (Linux) only: an amount is clipped by 1 px.',
  '[T-1] /transactions @820': 'Fails on CI (Linux) only: an amount is clipped by 1 px.',
  '[T-1] /transactions @1440': 'Fails on CI (Linux) only: an amount is clipped by 1 px.',
  '[T-2] /transactions @320': 'Transaction rows are unreadable on phones.',
  '[T-2] /transactions @390': 'Transaction rows are unreadable on phones.',
};

test.beforeEach(({}, testInfo) => {
  const reason = KNOWN_DEFECTS[testInfo.title];
  test.fixme(reason !== undefined, reason);
});

function run<T>(page: Page, job: ProbeJob): Promise<T> {
  return page.evaluate(probe, job) as Promise<T>;
}

async function open(page: Page, path: string, width: number, height = HEIGHT): Promise<void> {
  await page.setViewportSize({ width, height });
  await openRoute(page, path);
  // Text metrics depend on the web font being in place.
  await page.evaluate(() => document.fonts.ready);
}

function offenderText(report: OffenderReport): string {
  const lines = report.shown.map(
    (o) => `  ${o.element} [${o.left} to ${o.right}, ${o.width}x${o.height}] "${o.text}"`,
  );
  const scrollers = report.unlabelledScrollers.map((s) => `  inside ${s}`);
  return [
    `${report.total} element(s) in main end beyond the viewport:`,
    ...lines,
    ...scrollers,
  ].join('\n');
}

async function checkDocument(page: Page): Promise<void> {
  const sizes = await run<DocumentSizes>(page, { kind: 'document' });
  if (sizes.scrollWidth <= sizes.clientWidth) return;
  const offenders = await run<OffenderReport>(page, { kind: 'offenders' });
  const message = `document scrollWidth ${sizes.scrollWidth} > clientWidth ${sizes.clientWidth} (viewport ${sizes.innerWidth})\n${offenderText(offenders)}`;
  expect(sizes.scrollWidth, message).toBeLessThanOrEqual(sizes.clientWidth);
}

// Every static route in app.routes.ts is opened by a test below or named in SKIPPED_ROUTES with the
// reason, so a route added later cannot escape the layout checks.
test('[routes] every static route in app.routes.ts is covered or skipped', () => {
  const declared = routePaths();
  const covered = new Set([
    routeKey(ROOT_ROUTE),
    routeKey(LOGIN_ROUTE),
    ...SHELL_ROUTES.map((r) => routeKey(r.path)),
  ]);
  const skipped = new Set(Object.keys(SKIPPED_ROUTES));

  const escaped = declared.filter((p) => !covered.has(p) && !skipped.has(p));
  expect(
    escaped,
    `routes in app.routes.ts that no layout test opens: ${escaped.join(', ')}`,
  ).toEqual([]);

  const stale = [...covered, ...skipped].filter((p) => !declared.includes(p));
  expect(stale, `listed here but gone from app.routes.ts: ${stale.join(', ')}`).toEqual([]);

  const both = [...skipped].filter((p) => covered.has(p));
  expect(both, 'a route is both covered and skipped').toEqual([]);
  expect(Object.values(SKIPPED_ROUTES).every((reason) => reason.length > 10)).toBe(true);
});

// V-1: no horizontal page scroll at any of ten widths.
test.describe('V-1 document width', () => {
  for (const route of [ROOT_ROUTE, ...SHELL_ROUTES.map((r) => r.path)]) {
    for (const width of WIDTHS) {
      test(`[V-1] ${route} @${width}`, async ({ page }) => {
        await open(page, route, width);
        if (route === ROOT_ROUTE) expect(new URL(page.url()).pathname).toBe('/dashboard');
        await checkDocument(page);
      });
    }
  }

  test.describe('logged out', () => {
    test.use({ storageState: { cookies: [], origins: [] } });
    for (const width of WIDTHS) {
      test(`[V-1] ${LOGIN_ROUTE} @${width}`, async ({ page }) => {
        await open(page, LOGIN_ROUTE, width);
        await checkDocument(page);
      });
    }
  });
});

// V-2: the same in phone landscape for the three phone-first screens.
test.describe('V-2 landscape', () => {
  for (const route of LANDSCAPE_ROUTES) {
    test(`[V-2] ${route} @${LANDSCAPE.width}x${LANDSCAPE.height}`, async ({ page }) => {
      await open(page, route, LANDSCAPE.width, LANDSCAPE.height);
      await checkDocument(page);
    });
  }
});

// V-4: nothing in main ends beyond the viewport, except inside a labelled, focusable scroll region.
test.describe('V-4 elements in main', () => {
  for (const { path } of SHELL_ROUTES) {
    for (const width of WIDTHS) {
      test(`[V-4] ${path} @${width}`, async ({ page }) => {
        await open(page, path, width);
        await expect(page.locator('main')).toHaveCount(1);
        const report = await run<OffenderReport>(page, { kind: 'offenders' });
        expect(report.total, offenderText(report)).toBe(0);
      });
    }
  }
});

// T-1: an amount is never clipped or ellipsised. An amount element is one whose whole text is an
// amount (the finder reads the text, so it also finds the tx-list `.amt`, the Dashboard `.kv` and
// `td.n` cells, account `.balance` and every `app-money`). A zero count on a page that shows
// money would mean the finder is blind, so the pages in SHELL_ROUTES marked `amountsRequired`
// fail on it.
test.describe('T-1 amounts', () => {
  for (const { path, amounts, amountsRequired } of SHELL_ROUTES) {
    if (!amounts) continue;
    for (const width of WIDTHS) {
      test(`[T-1] ${path} @${width}`, async ({ page }) => {
        await open(page, path, width);
        const report = await run<AmountReport>(page, { kind: 'amounts' });
        test.info().annotations.push({ type: 'amounts', description: String(report.count) });
        if (amountsRequired) expect(report.count, 'no amount found on the page').toBeGreaterThan(0);
        const lines = report.failures
          .slice(0, 8)
          .map((f) => `  ${f.element} "${f.text}" ${f.width}x${f.height}: ${f.problem}`);
        expect(
          report.failures.length,
          `${report.failures.length} of ${report.count} amount(s) clipped:\n${lines.join('\n')}`,
        ).toBe(0);
      });
    }
  }
});

// T-2: a transaction row shows payee, signed amount, category and account without opening it.
//
// Criterion, from the row DOM (button.row > .rt payee, .category, .acct, .amt .ft-amount): for every
// laid-out row,
//  - the four elements exist and are displayed (the Account cell may be absent only when the list
//    carries `no-account`, i.e. it is filtered to one account);
//  - the amount text starts with a sign ("+" for credits, "−" for debits);
//  - a cell that has text is not squeezed: its usable width (the cell, or its parent when the cell is
//    inline, minus padding, cut by any ancestor that clips sideways) is at least 3 average characters
//    of its own font, and at least min(3, length) of its characters really lie inside that box;
//  - the payee shows at least min(14, length) characters inside its box. A payee of 12 characters that
//    is fully shown passes; a longer payee that shows 9 does not. This follows T-2 (14 visible
//    characters where the payee is longer).
// Characters are non-space ones, counted with a Range per character, so wrapping, ellipsis and clipping
// all count the same way: a character is visible if its box lies inside the cell box. Ignoring spaces
// makes "14 characters" a little stricter than counting them.
const MIN_CELL_CHARS = 3;
const MIN_PAYEE_CHARS = 14;

function cellProblem(name: string, cell: CellReport, minChars: number): string | null {
  if (!cell.present) return `${name} missing`;
  if (!cell.shown) return `${name} not displayed`;
  if (!cell.text) return null;
  const needed = Math.min(minChars, cell.length);
  if (cell.boxWidth < MIN_CELL_CHARS * cell.charWidth)
    return `${name} box ${cell.boxWidth}px < ${MIN_CELL_CHARS} chars (${cell.charWidth}px each) for "${cell.text}"`;
  if (cell.visibleChars < needed)
    return `${name} shows ${cell.visibleChars} of ${cell.length} chars (needs ${needed}; box ${cell.boxWidth}px) for "${cell.text}"`;
  return null;
}

test.describe('T-2 transaction rows', () => {
  for (const width of PHONE_WIDTHS) {
    test(`[T-2] /transactions @${width}`, async ({ page }) => {
      await open(page, '/transactions', width);
      const report = await run<RowsReport>(page, { kind: 'rows' });
      expect(report.rows.length, 'no transaction rows on the page').toBeGreaterThan(0);

      const failures: string[] = [];
      for (const row of report.rows) {
        const problems = [
          cellProblem('payee', row.payee, MIN_PAYEE_CHARS),
          cellProblem('category', row.category, MIN_CELL_CHARS),
          report.accountColumn ? cellProblem('account', row.account, MIN_CELL_CHARS) : null,
          !row.amount.shown
            ? 'amount not displayed'
            : /^[+−-]/.test(row.amount.text)
              ? null
              : `amount "${row.amount.text}" has no sign`,
        ].filter((p): p is string => p !== null);
        if (problems.length) failures.push(`row ${row.id}: ${problems.join('; ')}`);
      }
      expect(
        failures.length,
        `${failures.length} of ${report.rows.length} rows unreadable:\n${failures.slice(0, 4).join('\n')}`,
      ).toBe(0);
    });
  }
});

// K-8: report-only. Under a coarse pointer, count the controls smaller than 44x44; never fails
// on the count (only on the emulation not taking effect, which would make the numbers meaningless).
test.describe('K-8 touch targets (report only)', () => {
  test.use({
    hasTouch: true,
    isMobile: true,
    viewport: { width: TOUCH_WIDTH, height: HEIGHT },
  });

  for (const { path } of SHELL_ROUTES) {
    test(`[K-8] ${path} @${TOUCH_WIDTH}`, async ({ page }) => {
      await openRoute(page, path);
      const report = await run<TargetReport>(page, {
        kind: 'targets',
        min: MIN_TARGET,
      });
      expect(report.coarse, '(pointer: coarse) does not match; the emulation failed').toBe(true);

      const summary = `${report.small} of ${report.interactive} controls under ${MIN_TARGET}x${MIN_TARGET}`;
      const worst = report.worst.map((w) => `${w.element} ${w.width}x${w.height} "${w.text}"`);
      test.info().annotations.push({ type: 'K-8', description: summary });
      for (const line of worst)
        test.info().annotations.push({ type: 'K-8 worst', description: line });
      await test.info().attach('k-8.json', {
        body: JSON.stringify({ route: path, width: TOUCH_WIDTH, ...report }, null, 2),
        contentType: 'application/json',
      });
      console.log(
        `K-8 ${path} @${TOUCH_WIDTH}: ${summary}; by tag ${JSON.stringify(report.byTag)}\n  ${worst.join('\n  ')}`,
      );
    });
  }
});
