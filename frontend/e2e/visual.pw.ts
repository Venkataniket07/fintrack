import { spawn, spawnSync, type ChildProcess } from 'node:child_process';
import { existsSync, rmSync } from 'node:fs';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import type { Locator, Page } from '@playwright/test';
import { expect, openRoute, test } from './fixtures';

// Screenshots of twelve screens at three widths against the seeded server (Setup: a fresh one of its
// own). The comparison limits and the animation and caret settings are in the `visual` project of
// playwright.config.ts. Baselines are made on CI only; locally the project is absent unless asked for.
//
// Masks. A mask is only for text that depends on the server's own clock (the browser clock is fixed,
// the server's is not). Nothing else is masked: not a money figure, a date from the data, a payee or
// a category.
//   Recurring  state words and marks of the month's payments (due, upcoming, missed, no statement turn
//              on today's date and a 5-day grace), the due, missed, upcoming and no-statement tallies
//              of the month strip (the same split, so Paid and the lead total stay visible), the
//              "next ..." date of a confirmed series, and its "N missed" badge.
//   Transfers, People  the date after "Last checked": the day the search last ran.
//   Import history (behind the Import dialog)  the Imported column: the day the statement was loaded.
//              It is hidden with a style, not covered by a mask, because a mask is drawn over the
//              dialog where the two overlap.
//   Jobs       the started or queued time of each job, and the Added time and the event times in
//              the detail panel.
//   Rules      the date after "since" in the In use card: the day the rule set was activated.
//   Settings   the date after "Last changed" of the password.
// A masked piece can change its width with the clock (a longer state word); that only moves what sits
// next to it by a few pixels, and the states of the fixture's November are final after 2026-12-05.

const WIDTHS = [390, 820, 1440] as const;
const HEIGHT = 900;
const WAIT_MS = 30_000;
const NO_LOGIN = { cookies: [], origins: [] };
const frontend = resolve(__dirname, '..');
const repo = resolve(frontend, '..');

const slug = (screen: string): string => screen.toLowerCase().replace(/[^a-z0-9]+/g, '-');

/** Marks the first match of `pattern` in each text node under `scope`, so that only that text is masked. */
async function markText(page: Page, scope: string, pattern: RegExp): Promise<void> {
  await page.evaluate(
    ({ scope, source }) => {
      const re = new RegExp(source);
      for (const root of document.querySelectorAll(scope)) {
        const nodes: Text[] = [];
        const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
        for (let n = walker.nextNode(); n; n = walker.nextNode()) nodes.push(n as Text);
        for (const node of nodes) {
          const match = re.exec(node.data);
          if (!match) continue;
          const range = document.createRange();
          range.setStart(node, match.index);
          range.setEnd(node, match.index + match[0].length);
          const span = document.createElement('span');
          span.setAttribute('data-visual-mask', '');
          // One box around the text, so the mask cannot cover a neighbour when the line wraps.
          span.style.whiteSpace = 'nowrap';
          range.surroundContents(span);
        }
      }
    },
    { scope, source: pattern.source },
  );
}

/** Hides the text of the matching elements, keeping their size. For what sits behind a popup. */
async function hide(page: Page, selector: string): Promise<void> {
  await page.addStyleTag({ content: `${selector} { visibility: hidden !important; }` });
}

async function shoot(
  page: Page,
  screen: string,
  width: number,
  masks: Locator[] = [],
): Promise<void> {
  // Text metrics, and so every line break, depend on the web font being in place.
  await page.evaluate(() => document.fonts.ready);
  await page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished)));
  await expect(page).toHaveScreenshot(`${slug(screen)}-${width}.png`, {
    mask: [...masks, page.locator('[data-visual-mask]')],
  });
}

async function open(page: Page, path: string, width: number): Promise<void> {
  await page.setViewportSize({ width, height: HEIGHT });
  await openRoute(page, path);
}

type Screen = {
  name: string;
  path: string;
  /** Gets the page into the state to photograph and returns what to mask. */
  prepare?: (page: Page) => Promise<Locator[]>;
};

const SCREENS: readonly Screen[] = [
  { name: 'Dashboard', path: '/dashboard' },
  { name: 'Transactions', path: '/transactions' },
  {
    name: 'Rules',
    path: '/rules',
    prepare: async (page) => {
      await markText(page, 'main', /(?<=since\s)\S.*\d{4}/);
      return [];
    },
  },
  { name: 'Accounts', path: '/accounts' },
  {
    name: 'Import dialog',
    path: '/imports/history',
    prepare: async (page) => {
      await page.getByRole('button', { name: 'Import statements', exact: true }).click();
      const dialog = page.locator('app-import-dialog');
      await expect(dialog.locator('#import-files')).toBeVisible();
      // The account list loads after the dialog opens; it must be in before the picture.
      await expect(dialog.locator('#import-account option')).not.toHaveCount(1);
      await hide(page, 'app-import-history table.imports tbody td:last-child');
      return [];
    },
  },
  {
    name: 'Recurring',
    path: '/recurring',
    prepare: async (page) => {
      await markText(page, 'app-recurring .mini .s', /(?<=next (?:about )?)\d{1,2} \w{3}/);
      return [
        page.locator('app-recurring .ti .mark, app-recurring .ti .rs, app-recurring .ti app-badge'),
        page.locator('app-recurring .strip > div:not(.lead)').filter({
          hasText: /^(Due|Missed|Upcoming|No statement)/,
        }),
        page.locator('app-recurring .mini .rp-r app-badge'),
      ];
    },
  },
  {
    name: 'Transfers',
    path: '/transfers',
    prepare: async (page) => {
      await markText(page, 'main', /(?<=Last checked ).+/);
      return [];
    },
  },
  {
    name: 'People',
    path: '/people',
    prepare: async (page) => {
      await markText(page, 'main', /(?<=Last checked ).+/);
      return [];
    },
  },
  {
    name: 'Jobs',
    path: '/jobs',
    prepare: async (page) => [
      page.locator('app-jobs table tbody td.num:last-child'),
      page.locator('app-jobs .facts dt:text-is("Added") + dd'),
      page.locator('app-jobs .events time'),
    ],
  },
];

for (const width of WIDTHS) {
  for (const screen of SCREENS) {
    test(`[X-1] ${screen.name} @${width}`, async ({ page }) => {
      await open(page, screen.path, width);
      const masks = (await screen.prepare?.(page)) ?? [];
      await shoot(page, screen.name, width, masks);
    });
  }
}

test.describe('logged out', () => {
  test.use({ storageState: NO_LOGIN });
  for (const width of WIDTHS) {
    test(`[X-1] Login @${width}`, async ({ page }) => {
      await open(page, '/login', width);
      await shoot(page, 'Login', width);
    });
  }
});

test.describe('settings', () => {
  for (const width of WIDTHS) {
    test(`[X-1] Settings @${width}`, async ({ page }) => {
      // The page behind the popup is one with no clock-dependent text.
      await open(page, '/transactions', width);
      await page.getByRole('button', { name: 'Your account' }).click();
      await page.getByRole('menuitem', { name: 'Settings' }).click();
      const dialog = page.getByRole('dialog');
      await expect(dialog.getByRole('heading', { name: 'Security' })).toBeVisible();
      await expect(dialog.getByText('Loading…')).toHaveCount(0);
      await markText(page, 'app-settings-dialog, [role="dialog"]', /(?<=Last changed )[^.]*\d{4}/);
      await shoot(page, 'Settings', width);
    });
  }
});

// Setup is only reachable on a server that has no password yet, so it gets one of its own, the way
// the smoke test does: its own folder, loopback, no breach lookup, the same built UI.
test.describe('setup, on a fresh server', () => {
  test.use({ storageState: NO_LOGIN });
  let work = '';
  let server: ChildProcess | undefined;
  let origin = '';

  function stop(child: ChildProcess | undefined): void {
    if (!child?.pid || child.exitCode !== null) return;
    // On Windows the virtualenv's python.exe starts the real interpreter as a child; kill the tree.
    if (process.platform === 'win32')
      spawnSync('taskkill', ['/pid', String(child.pid), '/T', '/F'], {
        windowsHide: true,
        timeout: 20_000,
      });
    else child.kill();
  }

  test.beforeAll(async () => {
    test.setTimeout(90_000);
    const ui = resolve(process.env['FINTRACK_E2E_UI'] ?? join(frontend, 'dist/frontend/browser'));
    if (!existsSync(join(ui, 'index.html')))
      throw new Error(`No built UI at ${ui} (no index.html). Run \`npm run build\` first.`);
    const python =
      process.env['FINTRACK_E2E_PYTHON'] ??
      join(repo, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python');

    work = await mkdtemp(join(tmpdir(), 'fintrack-pw-visual-'));
    // Last resort if the runner is killed before afterAll: the server must not outlive it.
    process.once('exit', () => {
      stop(server);
      rmSync(work, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
    });
    let log = '';
    const child = spawn(python, [join(__dirname, 'server.py'), work, ui], {
      windowsHide: true,
      stdio: ['ignore', 'pipe', 'pipe'],
      env: { ...process.env, FINTRACK_BREACH_CHECK: 'off', FINTRACK_E2E_NO_PASSWORD: '1' },
    });
    server = child;
    child.on('error', (error) => {
      log += error.stack ?? String(error);
    });
    child.stdout?.on('data', (data) => {
      log += data;
    });
    child.stderr?.on('data', (data) => {
      log += data;
    });

    const until = async <T>(
      label: string,
      probe: () => Promise<T | false | undefined> | T | false | undefined,
    ): Promise<T> => {
      const end = Date.now() + WAIT_MS;
      while (Date.now() < end) {
        if (child.exitCode !== null) throw new Error(`Fresh server exited:\n${log}`);
        const result = await probe();
        if (result) return result;
        await delay(100);
      }
      throw new Error(`Timed out waiting for ${label}\n${log}`);
    };
    origin = await until(
      'the fresh server address',
      () => log.match(/URL=(http:\/\/127\.0\.0\.1:\d+)/)?.[1],
    );
    await until('the fresh server', async () => {
      try {
        return (await fetch(`${origin}/api/auth/status`)).ok;
      } catch {
        return false;
      }
    });
  });

  test.afterAll(async () => {
    const child = server;
    stop(child);
    if (child && child.exitCode === null)
      await Promise.race([new Promise((done) => child.once('exit', done)), delay(5000)]);
    if (work) await rm(work, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
  });

  for (const width of WIDTHS) {
    test(`[X-1] Setup @${width}`, async ({ page }) => {
      await page.setViewportSize({ width, height: HEIGHT });
      await page.goto(`${origin}/setup`);
      await page.waitForLoadState('networkidle');
      await expect(page.getByRole('heading', { level: 1, name: 'Set a password' })).toBeVisible();
      // The first field takes focus after the first render; the ring must be in the picture or not at all.
      await expect(page.locator('#code')).toBeFocused();
      await shoot(page, 'Setup', width);
    });
  }
});
