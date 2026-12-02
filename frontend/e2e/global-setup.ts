import { spawn, spawnSync, type ChildProcess } from 'node:child_process';
import { existsSync, rmSync } from 'node:fs';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { request } from '@playwright/test';

// Starts the scratch server (server.py), loads the invented fixtures (seed.mjs), logs in once and
// saves the cookie. The tests read the address and the cookie file from these two variables.
export const BASE_URL_VARIABLE = 'FINTRACK_E2E_BASE_URL';
export const STATE_FILE_VARIABLE = 'FINTRACK_E2E_STORAGE_STATE';

const PASSWORD = 'browser-test-password';
const frontend = resolve(__dirname, '..');
const repo = resolve(frontend, '..');

function stop(child: ChildProcess | undefined): void {
  if (!child?.pid || child.exitCode !== null) return;
  // On Windows the virtualenv's python.exe starts the real interpreter as a child; kill the tree.
  if (process.platform === 'win32')
    spawnSync('taskkill', ['/pid', String(child.pid), '/T', '/F'], { windowsHide: true });
  else child.kill();
}

async function until<T>(
  label: string,
  test: () => Promise<T | false | undefined> | T | false | undefined,
): Promise<T> {
  const end = Date.now() + 30_000;
  while (Date.now() < end) {
    const result = await test();
    if (result) return result;
    await delay(100);
  }
  throw new Error(`Timed out waiting for ${label}`);
}

export default async function globalSetup(): Promise<() => Promise<void>> {
  const ui = resolve(process.env['FINTRACK_E2E_UI'] ?? join(frontend, 'dist/frontend/browser'));
  console.log(`Built UI: ${ui}`);
  if (!process.env['FINTRACK_E2E_UI'])
    console.warn(
      'Using the default build folder: it may be stale. Run `npm run build` first, or set FINTRACK_E2E_UI.',
    );
  if (!existsSync(join(ui, 'index.html')))
    throw new Error(
      `No built UI at ${ui} (no index.html). Run \`npm run build\` or set FINTRACK_E2E_UI.`,
    );

  const python =
    process.env['FINTRACK_E2E_PYTHON'] ??
    join(repo, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python');
  const work = await mkdtemp(join(tmpdir(), 'fintrack-pw-'));
  let server: ChildProcess | undefined;
  let log = '';
  let cleaned = false;

  const cleanup = async (): Promise<void> => {
    if (cleaned) return;
    cleaned = true;
    const child = server;
    stop(child);
    if (child && child.exitCode === null)
      await Promise.race([new Promise((done) => child.once('exit', done)), delay(5000)]);
    await rm(work, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
  };
  // Last resort if the runner is killed before teardown: the server must not outlive it.
  process.once('exit', () => {
    stop(server);
    rmSync(work, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
  });

  try {
    server = spawn(python, [join(__dirname, 'server.py'), work, ui], {
      windowsHide: true,
      stdio: ['ignore', 'pipe', 'pipe'],
      env: { ...process.env, FINTRACK_BREACH_CHECK: 'off', FINTRACK_E2E_FROZEN_CLOCK: '1' },
    });
    const started = server;
    started.on('error', (error) => {
      log += error.stack ?? String(error);
    });
    started.stdout?.on('data', (data) => {
      log += data;
    });
    started.stderr?.on('data', (data) => {
      log += data;
    });

    const url = await until('the scratch server address', () => {
      if (started.exitCode !== null) throw new Error(`Scratch server exited:\n${log}`);
      return log.match(/URL=(http:\/\/127\.0\.0\.1:\d+)/)?.[1];
    });
    await until('the scratch server', async () => {
      try {
        return (await fetch(`${url}/api/auth/status`)).ok;
      } catch {
        return false;
      }
    });
    console.log(`Scratch server: ${url}`);

    const seed = spawnSync(process.execPath, [join(__dirname, 'seed.mjs'), url, '--self-check'], {
      cwd: frontend,
      encoding: 'utf8',
      windowsHide: true,
      timeout: 120_000,
    });
    if (seed.status !== 0)
      throw new Error(
        `Seeding failed (${seed.status ?? seed.error}):\n${seed.stdout}${seed.stderr}`,
      );

    const stateFile = join(work, 'storage-state.json');
    const api = await request.newContext({ baseURL: url });
    try {
      const login = await api.post('/api/auth/login', { data: { password: PASSWORD } });
      if (!login.ok()) throw new Error(`Login failed: ${login.status()} ${await login.text()}`);
      await api.storageState({ path: stateFile });
    } finally {
      await api.dispose();
    }

    process.env[BASE_URL_VARIABLE] = url;
    process.env[STATE_FILE_VARIABLE] = stateFile;
  } catch (error) {
    console.error(`Setup failed; server log:\n${log}`);
    await cleanup();
    throw error;
  }
  return cleanup;
}
