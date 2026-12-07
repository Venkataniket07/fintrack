import { appendFileSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import type { Page } from '@playwright/test';
import { expect, test, openRoute } from './fixtures';

// axe-core is injected straight from node_modules (@axe-core/playwright is not approved). Only
// violations count; "incomplete" results (axe could not decide) are not failures.

const AXE_FILE = resolve(__dirname, '..', 'node_modules', 'axe-core', 'axe.min.js');
const ROUTES_FILE = resolve(__dirname, '..', 'src', 'app', 'app.routes.ts');
const KNOWN_FILE = join(__dirname, 'a11y-known.json');

const WIDTHS = [390, 1440] as const;
const HEIGHT = 900;
// WCAG 2.2 AA only. Best-practice rules are left out: they are advice, not a standard the
// acceptance criteria name, and they would make the baseline depend on axe's list of opinions.
const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];

// Routes the seeded, logged-in server cannot show by their own address.
const SKIPPED: Record<string, string> = {
  '/setup': 'a server that already has a password sends /setup to /login',
  '/rules/preview/:runId': 'needs a rules run id that the seed does not create',
};

interface Known {
  rule: string;
  route: string;
  width: number;
  target: string;
  reason: string;
}
interface Found {
  rule: string;
  route: string;
  width: number;
  target: string;
}
interface AxeNode {
  target: unknown[];
}
interface AxeViolation {
  id: string;
  nodes: AxeNode[];
}

// Reads the router table as text, the way a build-free spec can. Only the top-level `routes` array
// is read; children of the one path-less parent are listed with no prefix.
function routePaths(): string[] {
  const source = readFileSync(ROUTES_FILE, 'utf8');
  const table = source.slice(source.indexOf('export const routes'));
  const paths = [...table.matchAll(/path:\s*'([^']*)'/g)].map((m) => m[1]);
  return [...new Set(paths)].filter((p) => p !== '' && p !== '**');
}

const allPaths = routePaths().map((p) => `/${p}`);
const LOGIN = '/login';
const loggedInRoutes = allPaths.filter((p) => p !== LOGIN && !(p in SKIPPED));

function loadKnown(): Known[] {
  return JSON.parse(readFileSync(KNOWN_FILE, 'utf8')) as Known[];
}

// A node's target is one selector, or a chain of them across frames and shadow roots.
function targetText(node: AxeNode): string {
  return node.target
    .map((part) => (Array.isArray(part) ? part.join(' ') : String(part)))
    .join(' >> ');
}

function sortFound<T extends Found>(items: T[]): T[] {
  return [...items].sort(
    (a, b) =>
      a.rule.localeCompare(b.rule) ||
      a.route.localeCompare(b.route) ||
      a.width - b.width ||
      a.target.localeCompare(b.target),
  );
}

const keyOf = (f: Found): string => JSON.stringify([f.rule, f.route, f.width, f.target]);

// The app sends a Content-Security-Policy without 'unsafe-inline', which blocks a script tag with
// inline text (what addScriptTag({ path }) creates). Evaluating the file through the DevTools
// protocol is not subject to the page's policy, so the policy stays as the app ships it.
const AXE_SOURCE = readFileSync(AXE_FILE, 'utf8');

async function injectAxe(page: Page): Promise<void> {
  await page.evaluate(`${AXE_SOURCE}\n;undefined`);
}

async function runAxe(page: Page): Promise<AxeViolation[]> {
  return page.evaluate(async (tags) => {
    // axe is a global added by the injected script.
    const axe = (window as unknown as { axe: { run: (c: Document, o: object) => Promise<any> } })
      .axe;
    const result = await axe.run(document, {
      runOnly: { type: 'tag', values: tags },
      resultTypes: ['violations'],
    });
    return result.violations.map((v: any) => ({
      id: v.id,
      nodes: v.nodes.map((n: any) => ({ target: n.target })),
    }));
  }, TAGS);
}

async function violationsOf(page: Page, route: string, width: number): Promise<Found[]> {
  await page.evaluate(() => document.fonts.ready);
  await injectAxe(page);
  const violations = await runAxe(page);
  const seen = new Map<string, Found>();
  for (const v of violations)
    for (const node of v.nodes) {
      const found = { rule: v.id, route, width, target: targetText(node) };
      seen.set(keyOf(found), found);
    }
  return sortFound([...seen.values()]);
}

function checkAgainstKnown(found: Found[], route: string, width: number): void {
  const known = loadKnown().filter((k) => k.route === route && k.width === width);
  const knownKeys = new Set(known.map(keyOf));
  const foundKeys = new Set(found.map(keyOf));

  const unknown = found.filter((f) => !knownKeys.has(keyOf(f)));
  const stale = known.filter((k) => !foundKeys.has(keyOf(k)));

  const lines: string[] = [];
  if (unknown.length)
    lines.push(
      `${unknown.length} violation(s) not in a11y-known.json (fix the page, or add an entry with a reason):`,
      ...unknown.map((f) => `  ${f.rule}  ${f.route} @${f.width}  ${f.target}`),
    );
  if (stale.length)
    lines.push(
      `${stale.length} stale entry(ies) in a11y-known.json (axe no longer reports them: remove them):`,
      ...stale.map(
        (k) => `  stale entry: remove it  ${k.rule}  ${k.route} @${k.width}  ${k.target}`,
      ),
    );
  expect(lines, lines.join('\n')).toEqual([]);
}

// Development aid: FINTRACK_E2E_A11Y_DUMP=<file> appends what axe found, one JSON object per line,
// so a new baseline (or two runs) can be compared without scraping the report.
function dump(found: Found[]): void {
  const file = process.env['FINTRACK_E2E_A11Y_DUMP'];
  if (!file) return;
  for (const f of found) appendFileSync(file, `${JSON.stringify(f)}\n`);
}

async function audit(page: Page, route: string, width: number): Promise<void> {
  await page.setViewportSize({ width, height: HEIGHT });
  await openRoute(page, route);
  const found = await violationsOf(page, route, width);
  dump(found);
  checkAgainstKnown(found, route, width);
}

test.describe('route coverage', () => {
  test('[K-11] every route is either audited or in the documented skip list', () => {
    const missing = Object.keys(SKIPPED).filter((p) => !allPaths.includes(p));
    expect(missing, `skip list names routes that no longer exist: ${missing}`).toEqual([]);
    const untested = allPaths.filter(
      (p) => p !== LOGIN && !loggedInRoutes.includes(p) && !(p in SKIPPED),
    );
    expect(untested).toEqual([]);
    expect(allPaths).toContain(LOGIN);
  });
});

for (const width of WIDTHS)
  for (const route of loggedInRoutes)
    test(`[K-11] ${route} @${width}`, async ({ page }) => {
      await audit(page, route, width);
    });

test.describe('without a saved login', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  for (const width of WIDTHS)
    test(`[K-11] ${LOGIN} @${width}`, async ({ page }) => {
      await audit(page, LOGIN, width);
    });
});

// K-1: the keyboard's way through the shell, pressed with real keys in a real browser.
test.describe('shell focus', () => {
  const activeId = (page: Page) => page.evaluate(() => document.activeElement?.id ?? '');

  test('[K-1] the skip link focuses main without a reload or a change of address', async ({
    page,
  }) => {
    await openRoute(page, '/transactions');
    await page.evaluate(() => ((window as unknown as { kept: number }).kept = 1));
    await page.keyboard.press('Tab');
    await expect(page.locator('.skip')).toBeFocused();
    await page.keyboard.press('Enter');
    expect(await activeId(page)).toBe('main');
    expect(new URL(page.url()).pathname).toBe('/transactions');
    expect(await page.evaluate(() => (window as unknown as { kept?: number }).kept)).toBe(1);
  });

  test('[K-1] a new page takes focus on main, a search on the same page does not', async ({
    page,
  }) => {
    await openRoute(page, '/transactions');
    await page.getByRole('link', { name: 'Rules' }).first().click();
    await expect(page).toHaveURL(/\/rules$/);
    await expect.poll(() => activeId(page)).toBe('main');

    await openRoute(page, '/transactions');
    const box = page.locator('#top-search');
    await box.click();
    await box.fill('rent');
    await box.press('Enter');
    await expect(page).toHaveURL(/q=rent/);
    expect(await activeId(page)).toBe('top-search');
  });

  test('[K-1] on a phone the page comes before the bottom bar in the tab order', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 390, height: HEIGHT });
    await openRoute(page, '/rules');
    const regions: string[] = [];
    for (let i = 0; i < 150; i++) {
      await page.keyboard.press('Tab');
      const region = await page.evaluate(() => {
        const el = document.activeElement;
        return el?.closest('nav.tabs') ? 'tabs' : el?.closest('main') ? 'main' : 'other';
      });
      regions.push(region);
      if (region === 'tabs') break;
    }
    expect(regions, 'Tab never reached the bottom bar').toContain('tabs');
    expect(regions, 'Tab found nothing in the page').toContain('main');
    expect(regions.lastIndexOf('main')).toBeLessThan(regions.indexOf('tabs'));
  });
});
