import { spawn, spawnSync, type ChildProcess } from 'node:child_process';
import { existsSync } from 'node:fs';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import {
  chromium,
  expect as baseExpect,
  test,
  type BrowserContext,
  type Page,
} from '@playwright/test';

// The browser smoke test: log in, import an invented two-row CSV, undo it, reload. It needs a fresh,
// unseeded server of its own (it checks exact saved rows), so it does not use the shared seeded
// server or the saved login from global-setup, and it never connects to anything else.

const PASSWORD = 'browser-test-password';
const WAIT_MS = 30_000;
const RUN_LIMIT_MS = 180_000;
const frontend = resolve(__dirname, '..');
const repo = resolve(frontend, '..');

const CSV =
  'Date,Narration,Withdrawal Amt.,Deposit Amt.,Closing Balance\n01/01/2025,SMOKE PAYMENT ONE,100.00,,900.00\n02/01/2025,SMOKE PAYMENT TWO,50.00,,850.00\n';

test.describe.configure({ mode: 'serial', timeout: RUN_LIMIT_MS });
const expect = baseExpect.configure({ timeout: WAIT_MS });

let work = '';
let server: ChildProcess | undefined;
let log = '';
let origin = '';
let startedAt = 0;
let keepWork = false;
let context: BrowserContext | undefined;
let page: Page | undefined;
const problems: string[] = [];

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

async function until<T>(
  label: string,
  test: () => Promise<T | false | undefined> | T | false | undefined,
): Promise<T> {
  const end = Date.now() + WAIT_MS;
  while (Date.now() < end) {
    const result = await test();
    if (result) return result;
    await delay(100);
  }
  throw new Error(`Timed out: ${label}`);
}

// Reads through the page's own session, as the signed-in app would.
async function api<T = unknown>(path: string): Promise<T> {
  return page!.evaluate(async (path) => {
    const response = await fetch(path);
    if (!response.ok) throw new Error(`${path}: ${response.status}`);
    return response.json();
  }, path) as Promise<T>;
}

// Exactly one visible, enabled button with exactly this text, then a real click on it.
async function click(text: string): Promise<void> {
  const exact = new RegExp(`^\\s*${text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\s*$`);
  const button = page!
    .locator('button:not(:disabled)')
    .filter({ hasText: exact })
    .filter({ visible: true });
  await expect(button, `button ${text}`).toHaveCount(1);
  await button.click();
}

type Transaction = { txn_date: string; amount_paise: number; direction: string };
type Import = { status: string; rows_new: number; file_stored: boolean };

test.beforeAll(async () => {
  // Hooks take the config's 30 seconds unless told otherwise; startup is bounded by its own waits.
  test.setTimeout(RUN_LIMIT_MS);
  startedAt = Date.now();
  const ui = resolve(process.env['FINTRACK_E2E_UI'] ?? join(frontend, 'dist/frontend/browser'));
  if (!existsSync(join(ui, 'index.html')))
    throw new Error(`No built UI at ${ui} (no index.html). Run \`npm run build\` first.`);
  const python =
    process.env['FINTRACK_E2E_PYTHON'] ??
    join(repo, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python');

  work = await mkdtemp(join(tmpdir(), 'fintrack-pw-smoke-'));
  const child = spawn(python, [join(__dirname, 'server.py'), work, ui], {
    windowsHide: true,
    stdio: ['ignore', 'pipe', 'pipe'],
    env: { ...process.env, FINTRACK_BREACH_CHECK: 'off' },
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

  origin = await until(
    'scratch server address',
    () => log.match(/URL=(http:\/\/127\.0\.0\.1:\d+)/)?.[1],
  );
  await until('scratch server ready', async () => {
    if (child.exitCode !== null) throw new Error(`Scratch server exited:\n${log}`);
    try {
      return (await fetch(`${origin}/api/auth/status`)).ok;
    } catch {
      return false;
    }
  });

  // A context of its own on a profile inside the scratch folder: no saved login, nothing shared.
  const executablePath = process.env['FINTRACK_E2E_BROWSER'] || undefined;
  const channel = executablePath ? undefined : process.env['FINTRACK_E2E_CHANNEL'] || undefined;
  context = await chromium.launchPersistentContext(join(work, 'profile'), {
    executablePath,
    channel,
    headless: true,
    baseURL: origin,
    viewport: { width: 1440, height: 900 },
    deviceScaleFactor: 1,
  });
  context.setDefaultTimeout(WAIT_MS);
  context.setDefaultNavigationTimeout(WAIT_MS);

  // The browser may only talk to the scratch server.
  await context.route(
    (url) => /^https?:$/.test(url.protocol) && url.origin !== origin,
    async (route) => {
      problems.push(`blocked request outside the scratch server: ${route.request().url()}`);
      await route.abort();
    },
  );
  context.on('weberror', (error) => problems.push(`page error: ${error.error()}`));
  context.on('console', (message) => {
    if (message.type() === 'error') problems.push(`console error: ${message.text()}`);
  });
  context.on('requestfailed', (request) =>
    problems.push(
      `request failed: ${request.method()} ${request.url()} ${request.failure()?.errorText}`,
    ),
  );
  context.on('response', (response) => {
    if (response.status() >= 400)
      problems.push(
        `response ${response.status()}: ${response.request().method()} ${response.url()}`,
      );
  });
  page = context.pages()[0] ?? (await context.newPage());
});

test.afterEach(async ({}, testInfo) => {
  if (testInfo.status === testInfo.expectedStatus) return;
  keepWork = true;
  if (!page || page.isClosed()) return;
  try {
    await writeFile(join(work, 'failure.txt'), await page.evaluate(() => document.body.innerText));
    await page.screenshot({ path: join(work, 'failure.png') });
  } catch {
    // The page may already be gone; the process log is still kept.
  }
});

test.afterAll(async () => {
  test.setTimeout(RUN_LIMIT_MS);
  // Bounded and named, so a browser that will not close fails here with a reason instead of
  // using up the whole hook timeout.
  const closed = context
    ? await Promise.race([
        context.close().then(
          () => true,
          () => true,
        ),
        delay(20_000, false),
      ])
    : true;
  if (!closed) {
    keepWork = true;
    console.error('Teardown: the browser context did not close within 20 seconds');
  }
  const child = server;
  stop(child);
  if (child && child.exitCode === null)
    await Promise.race([new Promise((done) => child.once('exit', done)), delay(5000)]);
  if (keepWork) {
    await writeFile(join(work, 'process.log'), log);
    console.error(`Artifacts: ${work}`);
  } else if (work) {
    await rm(work, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
  }
  expect(Date.now() - startedAt, 'whole run within 180 seconds').toBeLessThan(RUN_LIMIT_MS);
});

test('login, CSV import (2 rows), undo, and reload persistence', async () => {
  const p = page!;

  // An unauthenticated visit to a protected page lands on the login form.
  await p.goto('/imports/history');
  await expect.poll(() => new URL(p.url()).pathname, { message: 'login redirect' }).toBe('/login');
  await expect(p.locator('#password').first()).toBeAttached();

  await p.locator('#password').fill(PASSWORD);
  await click('Log in');
  await expect(p.locator('app-import-history').first(), 'signed-in history').toBeAttached();

  expect((await api<{ total: number }>('/api/transactions')).total).toBe(0);
  await click('Import statements');
  await expect(p.locator('#import-files').first(), 'file input').toBeAttached();

  const file = join(work, 'smoke.csv');
  await writeFile(file, CSV);
  await p.locator('#import-files').first().setInputFiles(file);
  await click('Import and check');
  const bank = p.locator('app-import-card select[id^="bank-"]').first();
  await expect(bank, 'bank choice').toBeAttached();
  // The native select sits behind the styled control and is not visible; set it directly.
  await bank.selectOption({ value: 'HDFC' }, { force: true });
  expect(
    (await api<{ total: number }>('/api/transactions')).total,
    'Preview must not save rows',
  ).toBe(0);
  const committed = p.waitForResponse(
    (r) => r.request().method() === 'POST' && new URL(r.url()).pathname === '/api/imports/commit',
  );
  await click('Import');
  const commit = (await (await committed).json()) as { steps: string };
  await expect
    .poll(
      () =>
        p.evaluate(
          () =>
            !document.querySelector('app-import-dialog') &&
            document.body.innerText.includes('smoke.csv'),
        ),
      { message: 'imported history', intervals: [100] },
    )
    .toBe(true);

  const rows = await api<{ total: number; items: Transaction[] }>('/api/transactions');
  expect(rows.total).toBe(2);
  expect(rows.items.map((r) => [r.txn_date, r.amount_paise, r.direction]).sort()).toEqual([
    ['2025-01-01', 10000, 'debit'],
    ['2025-01-02', 5000, 'debit'],
  ]);
  let history = await api<Import[]>('/api/imports');
  expect(history).toHaveLength(1);
  expect(history[0].status).toBe('active');
  expect(history[0].rows_new).toBe(2);

  await expect(p.locator('#result-title').first(), 'import result').toHaveText(
    /^Statement imported$/,
  );
  // The page on screen is built again when the import ends and once more when the steps after it
  // (payees, suggestions) end; an undo panel opened before that second build would be thrown away.
  await p.evaluate(() =>
    document.querySelector('app-import-history')?.setAttribute('data-first-build', ''),
  );
  if (commit.steps === 'running')
    await expect(
      p.locator('app-import-history:not([data-first-build])'),
      'page built again after the steps',
    ).toBeAttached();
  await click('Close');
  await click('smoke.csv');
  await click('Undo');
  await click('Undo import');
  await expect(p.locator('body'), 'undo notice').toContainText('2 rows removed', {
    useInnerText: true,
  });
  expect((await api<{ total: number }>('/api/transactions')).total).toBe(0);
  history = await api<Import[]>('/api/imports');
  expect(history).toHaveLength(1);
  expect(history[0].status).toBe('undone');
  expect(history[0].file_stored).toBe(true);

  await p.reload();
  await expect
    .poll(
      () =>
        p.evaluate(
          () =>
            !!document.querySelector('app-import-history') &&
            document.body.innerText.includes('Undone'),
        ),
      { message: 'persisted undo', intervals: [100] },
    )
    .toBe(true);
  expect((await api<{ total: number }>('/api/transactions')).total).toBe(0);
  expect(problems, 'Browser errors').toEqual([]);
});
