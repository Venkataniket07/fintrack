import { execFileSync } from 'node:child_process';
import { join } from 'node:path';
import type { Page } from '@playwright/test';
import { expect, openRoute, test } from './fixtures';
import {
  EXPECTED_CHECKS,
  applyKnownDefect,
  findKnownDefect,
  loadKnownDefects,
  loadReportOnly,
  titleOf,
  titleOfDefect,
  type KnownDefect,
  type ReportOnlyGap,
} from './known-defects';
import {
  HEIGHT,
  LANDSCAPE,
  SHELL_ROUTES,
  TOUCH_WIDTH,
  WIDTHS,
  probe,
  routePaths,
  type DocumentSizes,
  type OffenderReport,
  type ProbeJob,
} from './layout-helpers';

// Guards for known-defects.json: the registry has to stay specific, complete and honest, because it is
// the one place where a failing layout test is allowed to be green.

const FRONTEND = join(__dirname, '..');
const DEFECT_FIELDS = ['id', 'route', 'width', 'check', 'criterion', 'reason', 'fixedIn'];
const REPORT_FIELDS = ['id', 'route', 'width', 'check', 'small', 'total', 'reason', 'fixedIn'];
const FIXED_IN = /^(unassigned|P[0-6]|F\d+)$/;
// Anything that could read as a pattern. Routes and checks are plain text in the registry.
const PATTERN_CHARS = /[*?[\]{}()|\\^$+:]/;

// The real route table plus '/', as the paths layout.pw.ts writes them (leading slash).
const REAL_ROUTES = new Set([
  '/',
  ...routePaths()
    .filter((p) => p !== '' && p !== '**')
    .map((p) => `/${p}`),
]);

const compare = (a: string | number, b: string | number): number => (a < b ? -1 : a > b ? 1 : 0);

function sortedByCheckRouteWidth(items: readonly KnownDefect[]): KnownDefect[] {
  return [...items].sort(
    (a, b) => compare(a.check, b.check) || compare(a.route, b.route) || a.width - b.width,
  );
}

function text(value: unknown): value is string {
  return typeof value === 'string' && value.trim() !== '';
}

function commonProblems(
  entry: Record<string, unknown>,
  fields: readonly string[],
  label: string,
): string[] {
  const problems: string[] = [];
  const keys = Object.keys(entry);
  for (const field of fields)
    if (!(field in entry) || entry[field] === '' || entry[field] == null)
      problems.push(`${label}: field "${field}" is missing or empty`);
  for (const key of keys)
    if (!fields.includes(key)) problems.push(`${label}: unexpected field "${key}"`);
  if (!Number.isInteger(entry['width']))
    problems.push(
      `${label}: width must be one whole number, got ${JSON.stringify(entry['width'])}`,
    );
  for (const field of ['route', 'check'])
    if (typeof entry[field] === 'string' && PATTERN_CHARS.test(entry[field] as string))
      problems.push(`${label}: "${field}" contains a pattern character: ${entry[field]}`);
  if (!text(entry['reason']) || (entry['reason'] as string).trim().length < 20)
    problems.push(`${label}: reason is too short to be a sentence`);
  else if (/[\r\n]/.test(entry['reason'] as string))
    problems.push(`${label}: reason must be one line`);
  if (!FIXED_IN.test(String(entry['fixedIn'])))
    problems.push(
      `${label}: fixedIn "${entry['fixedIn']}" is not a phase, a track F item or "unassigned"`,
    );
  if (typeof entry['route'] === 'string' && !REAL_ROUTES.has(entry['route']))
    problems.push(`${label}: route "${entry['route']}" is not in app.routes.ts`);
  return problems;
}

function defectProblems(defects: unknown): string[] {
  if (!Array.isArray(defects)) return ['known-defects.json must be an array'];
  const problems: string[] = [];
  const ids = new Set<string>();
  const titles = new Set<string>();
  for (const [index, raw] of defects.entries()) {
    const entry = raw as Record<string, unknown>;
    const label = `entry ${index + 1} (${entry['id']})`;
    problems.push(...commonProblems(entry, DEFECT_FIELDS, label));
    if (!/^KD-\d{3}$/.test(String(entry['id'])))
      problems.push(`${label}: id must look like KD-001`);
    if (ids.has(String(entry['id']))) problems.push(`${label}: duplicate id`);
    ids.add(String(entry['id']));
    const check = entry['check'];
    if (!(EXPECTED_CHECKS as readonly unknown[]).includes(check))
      problems.push(`${label}: check "${check}" is not one of ${EXPECTED_CHECKS.join(', ')}`);
    if (!(EXPECTED_CHECKS as readonly unknown[]).includes(entry['criterion']))
      problems.push(
        `${label}: criterion "${entry['criterion']}" is not one of ${EXPECTED_CHECKS.join(', ')}`,
      );
    const width = entry['width'];
    const widthOk =
      check === 'V-2' ? width === LANDSCAPE.width : (WIDTHS as readonly unknown[]).includes(width);
    if (!widthOk) problems.push(`${label}: width ${width} is not a width that ${check} runs at`);
    if (Number.isInteger(width)) {
      const title = titleOf(String(check), String(entry['route']), width as number);
      if (titles.has(title)) problems.push(`${label}: two entries for ${title}`);
      titles.add(title);
    }
  }
  if (!problems.length) {
    const wanted = sortedByCheckRouteWidth(defects as KnownDefect[]).map((d) => d.id);
    if (wanted.join() !== (defects as KnownDefect[]).map((d) => d.id).join())
      problems.push('entries are not sorted by check, route, width');
  }
  return problems;
}

function reportOnlyProblems(gaps: unknown): string[] {
  if (!Array.isArray(gaps)) return ['known-report-only.json must be an array'];
  const problems: string[] = [];
  const ids = new Set<string>();
  const shellPaths = SHELL_ROUTES.map((r) => r.path);
  for (const [index, raw] of gaps.entries()) {
    const entry = raw as Record<string, unknown>;
    const label = `report-only entry ${index + 1} (${entry['id']})`;
    problems.push(...commonProblems(entry, REPORT_FIELDS, label));
    if (!/^KR-\d{3}$/.test(String(entry['id'])))
      problems.push(`${label}: id must look like KR-001`);
    if (ids.has(String(entry['id']))) problems.push(`${label}: duplicate id`);
    ids.add(String(entry['id']));
    if (entry['check'] !== 'K-8') problems.push(`${label}: only K-8 is report-only`);
    if (entry['width'] !== TOUCH_WIDTH) problems.push(`${label}: K-8 runs at ${TOUCH_WIDTH}`);
    if (!shellPaths.includes(String(entry['route'])))
      problems.push(`${label}: route is not a shell route that K-8 opens`);
    const { small, total } = entry as { small: unknown; total: unknown };
    if (
      !Number.isInteger(small) ||
      !Number.isInteger(total) ||
      (small as number) < 0 ||
      (total as number) < 1 ||
      (small as number) > (total as number)
    )
      problems.push(`${label}: small ${small} of total ${total} is not a count`);
  }
  const routes = (gaps as ReportOnlyGap[]).map((g) => g.route);
  if (JSON.stringify([...routes].sort(compare)) !== JSON.stringify(routes))
    problems.push('report-only entries are not sorted by route');
  return problems;
}

// The titles layout.pw.ts really registers, asked of Playwright itself so the list cannot drift from
// the spec file. A shared title builder would only prove the builder agrees with itself, not that the
// tests are named that way. `--list` loads the file without running it or the global setup, so it is
// cheap (about a second) and needs no browser or server.
let titles: string[] | undefined;
function layoutTitles(): string[] {
  if (titles) return titles;
  const env = { ...process.env };
  for (const key of Object.keys(env)) if (/^(PW_|PLAYWRIGHT_)/.test(key)) delete env[key];
  const output = execFileSync(
    process.execPath,
    [
      require.resolve('@playwright/test/cli'),
      'test',
      '-c',
      join(__dirname, 'playwright.config.ts'),
      '--project=layout',
      '--list',
      '--reporter=json',
    ],
    { cwd: FRONTEND, env, encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 },
  );
  interface Suite {
    suites?: Suite[];
    specs?: Array<{ title: string }>;
  }
  const report = JSON.parse(output) as Suite & { errors: unknown[] };
  expect(report.errors, 'playwright could not list the layout tests').toEqual([]);
  const found: string[] = [];
  const walk = (suite: Suite): void => {
    for (const child of suite.suites ?? []) walk(child);
    for (const spec of suite.specs ?? []) found.push(spec.title);
  };
  walk(report);
  titles = found;
  return found;
}

test.describe('known-defects.json', () => {
  test('is well formed: every field set, unique ids, sorted, no pattern in route, width or check', () => {
    const problems = defectProblems(loadKnownDefects());
    expect(problems, problems.join('\n')).toEqual([]);
  });

  test('every entry names exactly one test that layout.pw.ts produces, and only those get test.fail', () => {
    const all = layoutTitles();
    expect(all.length, 'the layout test list looks empty').toBeGreaterThan(300);
    expect(all).toContain('[V-1] / @320');
    expect(all).toContain(`[V-2] /dashboard @${LANDSCAPE.width}x${LANDSCAPE.height}`);
    expect(new Set(all).size, 'layout.pw.ts has two tests with the same title').toBe(all.length);

    const defects = loadKnownDefects();
    const missing = defects
      .map(titleOfDefect)
      .filter((title) => all.filter((t) => t === title).length !== 1);
    expect(missing, `entries with no single matching test:\n${missing.join('\n')}`).toEqual([]);

    // The same lookup the beforeEach in layout.pw.ts uses, over every real title.
    const annotated = all.filter((title) => applyKnownDefect({ title }) !== undefined);
    expect(annotated.length, 'registry entries and test.fail annotations differ').toBe(
      defects.length,
    );
    expect([...annotated].sort(compare)).toEqual(defects.map(titleOfDefect).sort(compare));
  });

  test('the lookup is exact string equality and nothing else', () => {
    const entry: KnownDefect = {
      id: 'KD-900',
      route: '/accounts',
      width: 390,
      check: 'V-1',
      criterion: 'V-1',
      reason: 'a synthetic entry used to test the lookup',
      fixedIn: 'unassigned',
    };
    const title = '[V-1] /accounts @390';
    expect(findKnownDefect(title, [entry])?.id, 'an exact entry must match').toBe('KD-900');

    // None of these may match the title above, whatever they look like.
    const lookalikes: Array<Partial<KnownDefect>> = [
      { route: '*' },
      { route: '/accounts*' },
      { route: '/account' },
      { route: '/accounts/' },
      { route: '/' },
      { route: '' },
      { width: 39 },
      { width: 3900 },
      { width: '*' as unknown as number },
      { check: 'V-*' },
      { check: 'V-4' },
      { check: '' },
    ];
    for (const change of lookalikes) {
      const found = findKnownDefect(title, [{ ...entry, ...change }]);
      expect(found, `${JSON.stringify(change)} must not match ${title}`).toBeUndefined();
    }
    // An entry for another width must not leak onto this one.
    expect(findKnownDefect(title, [{ ...entry, width: 320 }])).toBeUndefined();
  });

  test('the report-only list (K-8) is well formed and is not part of the expected failures', () => {
    const problems = reportOnlyProblems(loadReportOnly());
    expect(problems, problems.join('\n')).toEqual([]);

    const all = layoutTitles();
    for (const gap of loadReportOnly()) {
      const title = `[${gap.check}] ${gap.route} @${gap.width}`;
      expect(
        all.filter((t) => t === title),
        `no single K-8 test for ${title}`,
      ).toHaveLength(1);
      expect(
        applyKnownDefect({ title }),
        `${title} must not be an expected failure`,
      ).toBeUndefined();
    }
  });
});

function run<T>(page: Page, job: ProbeJob): Promise<T> {
  return page.evaluate(probe, job) as Promise<T>;
}

// layout.pw.ts keeps its document check private (it is the test body), so this repeats it: the same
// `probe` job reads scrollWidth and clientWidth, and the check fails when the first is larger.
const overflows = (sizes: DocumentSizes): boolean => sizes.scrollWidth > sizes.clientWidth;

test.describe('negative test', () => {
  const route = '/accounts';
  const width = 390;

  test(`a fresh overflow on ${route} @${width} is reported and no registry entry hides it`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: HEIGHT });
    await openRoute(page, route);

    // The route is clean today, so any overflow below comes from the injected element.
    expect(overflows(await run<DocumentSizes>(page, { kind: 'document' })), 'not clean first').toBe(
      false,
    );
    expect((await run<OffenderReport>(page, { kind: 'offenders' })).total).toBe(0);

    await page.evaluate((wide) => {
      const el = document.createElement('div');
      el.id = 'injected-overflow';
      el.textContent = 'injected';
      el.style.width = `${wide}px`;
      el.style.height = '10px';
      (document.querySelector('main') ?? document.body).appendChild(el);
    }, width * 2);

    // (a) both layout checks see it.
    const sizes = await run<DocumentSizes>(page, { kind: 'document' });
    expect(overflows(sizes), `document ${sizes.scrollWidth} vs ${sizes.clientWidth}`).toBe(true);
    const offenders = await run<OffenderReport>(page, { kind: 'offenders' });
    expect(offenders.total, 'the element check did not see the injected element').toBeGreaterThan(
      0,
    );

    // (b) nothing in the registry would mark the two tests of this route and width as expected failures.
    for (const check of ['V-1', 'V-4']) {
      const title = titleOf(check, route, width);
      expect(findKnownDefect(title), `${title} is suppressed by the registry`).toBeUndefined();
      expect(applyKnownDefect({ title }), `${title} would get test.fail`).toBeUndefined();
    }
  });
});
