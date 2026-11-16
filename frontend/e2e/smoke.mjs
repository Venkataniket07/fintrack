import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { mkdtemp, readFile, writeFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { resolve, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { setTimeout as delay } from 'node:timers/promises';

const root = fileURLToPath(new URL('../../', import.meta.url));
const ui = resolve(process.env.FINTRACK_E2E_UI ?? join(root, 'frontend/dist/frontend/browser'));
assert(existsSync(join(ui, 'index.html')), 'Build the frontend before running the smoke test');
const browser =
  process.env.FINTRACK_E2E_BROWSER ??
  [
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    '/usr/bin/google-chrome',
    '/usr/bin/chromium',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  ].find(existsSync);
assert(browser, 'Set FINTRACK_E2E_BROWSER to a Chrome/Chromium/Edge executable');
const python =
  process.env.FINTRACK_E2E_PYTHON ??
  join(root, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python');
const work = await mkdtemp(join(tmpdir(), 'fintrack-e2e-'));
const children = [];
let log = '',
  socket,
  sequence = 0;
const pending = new Map();
const errors = [];
const deadline = setTimeout(() => {
  for (const child of children) child.kill();
  console.error(`Smoke test exceeded 180 seconds; scratch directory: ${work}`);
  process.exit(1);
}, 180_000);

function start(command, args) {
  const child = spawn(command, args, { windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
  children.push(child);
  child.on('error', (error) => {
    log += error.stack;
  });
  child.stdout.on('data', (data) => {
    log += data;
  });
  child.stderr.on('data', (data) => {
    log += data;
  });
  return child;
}

async function wait(label, test) {
  const end = Date.now() + 30_000;
  while (Date.now() < end) {
    const result = await test();
    if (result) return result;
    await delay(100);
  }
  throw new Error(`Timed out: ${label}`);
}

function send(method, params = {}) {
  return new Promise((resolve, reject) => {
    const id = ++sequence;
    const timer = setTimeout(() => {
      pending.delete(id);
      reject(new Error(`CDP timeout: ${method}`));
    }, 10_000);
    pending.set(id, { resolve, reject, timer });
    socket.send(JSON.stringify({ id, method, params }));
  });
}

async function evaluate(fn, arg) {
  const result = await send('Runtime.evaluate', {
    expression: `(${fn})(${JSON.stringify(arg) ?? ''})`,
    awaitPromise: true,
    returnByValue: true,
  });
  assert(!result.exceptionDetails, JSON.stringify(result.exceptionDetails));
  return result.result.value;
}

async function click(text) {
  const point = await wait(`button ${text}`, () =>
    evaluate((text) => {
      const buttons = [...document.querySelectorAll('button')].filter(
        (b) => b.textContent.trim() === text && b.getClientRects().length && !b.disabled,
      );
      if (buttons.length !== 1) return false;
      buttons[0].scrollIntoView({ block: 'center' });
      const rect = buttons[0].getBoundingClientRect();
      const point = { x: rect.x + rect.width / 2, y: rect.y + rect.height / 2 };
      if (!buttons[0].contains(document.elementFromPoint(point.x, point.y))) return false;
      return point;
    }, text),
  );
  await send('Input.dispatchMouseEvent', {
    type: 'mousePressed',
    ...point,
    button: 'left',
    clickCount: 1,
  });
  await send('Input.dispatchMouseEvent', {
    type: 'mouseReleased',
    ...point,
    button: 'left',
    clickCount: 1,
  });
}

async function api(path) {
  return evaluate(async (path) => {
    const response = await fetch(path);
    if (!response.ok) throw new Error(`${path}: ${response.status}`);
    return response.json();
  }, path);
}

try {
  const server = start(python, [join(root, 'frontend/e2e/server.py'), work, ui]);
  const url = await wait(
    'scratch server address',
    () => log.match(/URL=(http:\/\/127\.0\.0\.1:\d+)/)?.[1],
  );
  await wait('scratch server ready', async () => {
    assert(server.exitCode === null, log);
    try {
      return (await fetch(`${url}/api/auth/status`)).ok;
    } catch {
      return false;
    }
  });
  start(browser, [
    '--headless=new',
    '--disable-gpu',
    '--no-first-run',
    '--no-default-browser-check',
    '--disable-background-networking',
    '--remote-debugging-port=0',
    `--user-data-dir=${join(work, 'profile')}`,
  ]);
  const port = await wait('browser debugger', async () => {
    try {
      return (await readFile(join(work, 'profile/DevToolsActivePort'), 'utf8')).split('\n')[0];
    } catch {
      return false;
    }
  });
  const target = await (
    await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: 'PUT' })
  ).json();
  socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    socket.onopen = resolve;
    socket.onerror = reject;
  });
  socket.onmessage = ({ data }) => {
    const message = JSON.parse(data);
    if (message.method === 'Runtime.exceptionThrown') errors.push(message.params);
    if (message.method === 'Runtime.consoleAPICalled' && message.params.type === 'error')
      errors.push(message.params);
    const call = pending.get(message.id);
    if (call) {
      pending.delete(message.id);
      clearTimeout(call.timer);
      if (message.error) call.reject(new Error(JSON.stringify(message.error)));
      else call.resolve(message.result);
    }
  };
  await send('Runtime.enable');
  await send('Page.enable');
  await send('Emulation.setDeviceMetricsOverride', {
    width: 1440,
    height: 900,
    deviceScaleFactor: 1,
    mobile: false,
  });
  await send('Page.navigate', { url: `${url}/imports/history` });
  await wait('login redirect', () =>
    evaluate(() => location.pathname === '/login' && !!document.querySelector('#password')),
  );
  await evaluate(() => document.querySelector('#password').focus());
  await send('Input.insertText', { text: 'browser-test-password' });
  await click('Log in');
  await wait('signed-in history', () =>
    evaluate(() => !!document.querySelector('app-import-history')),
  );
  console.log('Login passed');
  assert.equal((await api('/api/transactions')).total, 0);
  await click('Import statements');
  await wait('file input', () => evaluate(() => !!document.querySelector('#import-files')));
  const csv =
    'Date,Narration,Withdrawal Amt.,Deposit Amt.,Closing Balance\n01/01/2025,SMOKE PAYMENT ONE,100.00,,900.00\n02/01/2025,SMOKE PAYMENT TWO,50.00,,850.00\n';
  const file = join(work, 'smoke.csv');
  await writeFile(file, csv);
  const { root: document } = await send('DOM.getDocument');
  const { nodeId } = await send('DOM.querySelector', {
    nodeId: document.nodeId,
    selector: '#import-files',
  });
  await send('DOM.setFileInputFiles', { nodeId, files: [file] });
  await click('Import and check');
  await wait('bank choice', () =>
    evaluate(() => !!document.querySelector('app-import-card select[id^="bank-"]')),
  );
  await evaluate(() => {
    const bank = document.querySelector('app-import-card select[id^="bank-"]');
    bank.value = 'HDFC';
    bank.dispatchEvent(new Event('change', { bubbles: true }));
  });
  assert.equal((await api('/api/transactions')).total, 0, 'Preview must not save rows');
  await click('Import');
  await wait('imported history', () =>
    evaluate(
      () =>
        !document.querySelector('app-import-dialog') &&
        document.body.innerText.includes('smoke.csv'),
    ),
  );
  const rows = await api('/api/transactions');
  assert.equal(rows.total, 2);
  assert.deepEqual(rows.items.map((r) => [r.txn_date, r.amount_paise, r.direction]).sort(), [
    ['2025-01-01', 10000, 'debit'],
    ['2025-01-02', 5000, 'debit'],
  ]);
  let history = await api('/api/imports');
  assert.equal(history.length, 1);
  assert.equal(history[0].status, 'active');
  assert.equal(history[0].rows_new, 2);
  console.log('Import passed: 2 rows');
  await wait('import result', () =>
    evaluate(() => document.querySelector('#result-title')?.textContent === 'Statement imported'),
  );
  await click('Close');
  await click('smoke.csv');
  await click('Undo');
  await click('Undo import');
  await wait('undo notice', () =>
    evaluate(() => document.body.innerText.includes('2 rows removed')),
  );
  assert.equal((await api('/api/transactions')).total, 0);
  history = await api('/api/imports');
  assert.equal(history.length, 1);
  assert.equal(history[0].status, 'undone');
  assert.equal(history[0].file_stored, true);
  console.log('Undo passed: 0 rows, original retained');
  await send('Page.reload');
  await wait('persisted undo', () =>
    evaluate(
      () =>
        !!document.querySelector('app-import-history') &&
        document.body.innerText.includes('Undone'),
    ),
  );
  assert.equal((await api('/api/transactions')).total, 0);
  assert.deepEqual(errors, [], 'Browser errors');
  console.log('PASS: login, CSV import (2 rows), undo, and reload persistence');
} catch (error) {
  if (socket?.readyState === WebSocket.OPEN) {
    try {
      await writeFile(join(work, 'failure.txt'), await evaluate(() => document.body.innerText));
      const shot = await send('Page.captureScreenshot');
      await writeFile(join(work, 'failure.png'), Buffer.from(shot.data, 'base64'));
    } catch {}
  }
  await writeFile(join(work, 'process.log'), log);
  console.error(`Artifacts: ${work}`);
  throw error;
} finally {
  clearTimeout(deadline);
  if (socket?.readyState === WebSocket.OPEN) {
    try {
      await send('Browser.close');
    } catch {}
  }
  socket?.close();
  for (const child of children.reverse()) {
    if (child.exitCode === null) {
      child.kill();
      await Promise.race([new Promise((resolve) => child.once('exit', resolve)), delay(5000)]);
    }
  }
  for (const call of pending.values()) clearTimeout(call.timer);
  // Keep scratch diagnostics on failure; the runner only owns this newly created directory.
  if (!existsSync(join(work, 'process.log')))
    await rm(work, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
}
