// Load the invented fixture set into a fresh scratch server through its public HTTP API, then optionally
// read it back and compare it with fixtures/expected.json.
//
//   node e2e/seed.mjs <baseUrl> [--password <pw>] [--self-check] [--check-only]
//
// Node built-ins only. It only ever talks to the loopback address it is given.
import { readFile } from 'node:fs/promises';
import { isDeepStrictEqual } from 'node:util';
import { setTimeout as delay } from 'node:timers/promises';

const fixtures = new URL('./fixtures/', import.meta.url);
const LOOPBACK = new Set(['127.0.0.1', 'localhost', '[::1]']);

function parseArgs(argv) {
  const options = {
    password: 'browser-test-password',
    selfCheck: false,
    checkOnly: false,
    baseUrl: null,
  };
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === '--password') options.password = argv[++i];
    else if (arg === '--self-check') options.selfCheck = true;
    else if (arg === '--check-only') {
      options.checkOnly = true;
      options.selfCheck = true;
    } else if (arg.startsWith('--')) throw new Error(`Unknown option ${arg}`);
    else if (options.baseUrl === null) options.baseUrl = arg;
    else throw new Error(`Unexpected argument ${arg}`);
  }
  if (!options.baseUrl)
    throw new Error('Usage: node e2e/seed.mjs <baseUrl> [--password <pw>] [--self-check]');
  if (!options.password) throw new Error('--password needs a value');
  const url = new URL(options.baseUrl);
  if (url.protocol !== 'http:' || !LOOPBACK.has(url.hostname))
    throw new Error(
      `Refusing ${url.origin}: only http on 127.0.0.1, localhost or [::1] is allowed`,
    );
  // 8000 is where `tasks run` serves the real app; the scratch server never uses it.
  if (url.port === '8000')
    throw new Error('Refusing port 8000: that is the real app, not the scratch server');
  options.origin = url.origin;
  return options;
}

class Client {
  #cookie = '';
  constructor(origin) {
    this.origin = origin;
  }

  async request(method, path, { json, form } = {}) {
    const headers = {};
    if (this.#cookie) headers.cookie = this.#cookie;
    let body;
    if (json !== undefined) {
      headers['content-type'] = 'application/json';
      body = JSON.stringify(json);
    } else if (form) body = form;
    // A redirect could leave the loopback address; none is expected from the API.
    const response = await fetch(this.origin + path, { method, headers, body, redirect: 'manual' });
    const set = response.headers.getSetCookie().find((c) => c.startsWith('fintrack_session='));
    if (set) this.#cookie = set.split(';')[0];
    const text = await response.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = text;
    }
    if (!response.ok) {
      const detail =
        typeof data === 'object' && data?.detail
          ? JSON.stringify(data.detail)
          : String(text).slice(0, 300);
      throw new Error(`${method} ${path} -> ${response.status} ${detail}`);
    }
    return data;
  }
  get = (path) => this.request('GET', path);
  post = (path, json) => this.request('POST', path, { json });
  patch = (path, json) => this.request('PATCH', path, { json });
}

const expected = JSON.parse(await readFile(new URL('expected.json', fixtures), 'utf8'));
const log = (message) => console.log(message);

async function allTransactions(client, query = '') {
  const items = [];
  for (let offset = 0; ; offset += 500) {
    const page = await client.get(
      `/api/transactions?limit=500&offset=${offset}${query ? '&' + query : ''}`,
    );
    items.push(...page.items);
    if (items.length >= page.total || page.items.length === 0) return items;
  }
}

async function waitForSteps(client, importId) {
  const end = Date.now() + 30_000;
  while (Date.now() < end) {
    const { status } = await client.get(`/api/imports/${importId}/steps`);
    if (status === 'done') return;
    if (status !== 'running')
      throw new Error(`After-import steps for import ${importId} ended as ${status}`);
    await delay(200);
  }
  throw new Error(`After-import steps for import ${importId} did not finish in 30 seconds`);
}

function must(condition, message) {
  if (!condition) throw new Error(message);
}

async function seed(client, password) {
  await client.post('/api/auth/login', { password });
  log('Logged in');
  const accounts = await client.get('/api/accounts');
  must(
    accounts.length === 0,
    'The server already holds accounts; seeding needs a fresh scratch database',
  );

  // Order matters: transfer suggestions are made from rows already imported, so B follows A and C follows B.
  for (const entry of expected.imports) {
    const bytes = await readFile(new URL(entry.file, fixtures));
    const form = new FormData();
    form.append('file', new Blob([bytes], { type: 'text/csv' }), entry.file);
    const preview = await client.request('POST', '/api/imports/preview', { form });
    must(
      preview.bank === entry.bank,
      `${entry.file}: bank ${preview.bank}, expected ${entry.bank}`,
    );
    must(
      preview.balance.status === 'pass',
      `${entry.file}: balance check ${preview.balance.status}`,
    );
    must(
      preview.rows === entry.rows,
      `${entry.file}: ${preview.rows} rows, expected ${entry.rows}`,
    );
    must(
      preview.rows_new === entry.rows,
      `${entry.file}: ${preview.rows_new} new rows, expected ${entry.rows}`,
    );
    const result = await client.post('/api/imports/commit', {
      token: preview.token,
      new_account: { kind: entry.kind, name: entry.name },
      expected_rows_new: preview.rows_new,
    });
    must(
      result.account_created && result.balance_check === 'pass',
      `${entry.file}: commit ${JSON.stringify(result)}`,
    );
    must(
      !result.counts_changed && result.rows_new === entry.rows,
      `${entry.file}: commit saved ${result.rows_new} rows`,
    );
    await waitForSteps(client, result.import_id);
    log(`Imported ${entry.file}: ${result.rows_new} rows into "${entry.name}"`);
  }

  const suggested = await client.get('/api/transfers?status=suggested');
  const toConfirm = suggested.items.filter(
    (l) => l.amount_paise === expected.transfers.confirmed.amount_paise,
  );
  must(
    toConfirm.length === 1,
    `Expected one suggested transfer of ${expected.transfers.confirmed.amount_paise} paise`,
  );
  await client.post(`/api/transfers/${toConfirm[0].id}/confirm`);
  log('Confirmed the A to B transfer; the B to C transfer stays suggested');

  const rows = await allTransactions(client);
  const manual = expected.special_rows.manual_category;
  const tutor = rows.filter((r) => r.narration.startsWith(manual.narration_starts));
  must(
    tutor.length === 1,
    `Expected one row starting ${manual.narration_starts}, found ${tutor.length}`,
  );
  await client.patch(`/api/transactions/${tutor[0].id}`, { category_key: manual.category_key });
  log(`Set the manual category ${manual.category_key} on one row`);

  const series = (await client.get('/api/recurring')).items;
  const find = (party, account) => {
    const hits = series.filter((s) => s.party_name === party && s.account_name === account);
    must(hits.length === 1, `Expected one recurring series for ${party} in ${account}`);
    return hits[0];
  };
  const wanted = (status) => expected.recurring.series.find((s) => s.status === status);
  for (const [status, action] of [
    ['confirmed', 'confirm'],
    ['dismissed', 'dismiss'],
  ]) {
    const w = wanted(status);
    await client.post(`/api/recurring/${find(w.party, w.account).id}/${action}`);
    log(`Recurring: ${action} ${w.party}`);
  }

  const person = expected.people[0];
  const created = await client.post('/api/people', { name: person.name });
  const alpha = (await allTransactions(client)).filter((r) => r.payee_name === person.name);
  must(
    alpha.length === person.count,
    `Expected ${person.count} rows for payee ${person.name}, found ${alpha.length}`,
  );
  const saved = await client.post('/api/people/links', {
    person_id: created.id,
    txn_ids: alpha.map((r) => r.id),
  });
  must(saved.linked === person.count, `Linked ${saved.linked} rows, expected ${person.count}`);
  log(`Linked ${saved.linked} rows to ${person.name}`);
}

const results = [];
function check(label, actual, want) {
  const ok = isDeepStrictEqual(actual, want);
  results.push(ok);
  console.log(`${ok ? 'PASS' : 'FAIL'} ${label}`);
  if (!ok)
    console.log(`     got      ${JSON.stringify(actual)}\n     expected ${JSON.stringify(want)}`);
}

const byLabel = (group) =>
  Object.fromEntries(group.lines.map((l) => [l.label, [l.amount_paise, l.count]]));
const byReason = (a, b) => `${a.reason}/${a.key}`.localeCompare(`${b.reason}/${b.key}`);
const leftOut = (excluded) =>
  excluded.lines
    .map((l) => ({
      reason: l.reason,
      key: l.key,
      count: l.count,
      debit_paise: l.debit_paise,
      credit_paise: l.credit_paise,
    }))
    .sort(byReason);
const missing = (coverage) =>
  Object.fromEntries(
    coverage.map((a) => [a.account_name, a.missing.map((m) => [m.date_from, m.date_to])]),
  );

async function selfCheck(client) {
  const h = expected.headline;
  const nov = expected.november;
  const oct = expected.october;

  const accounts = await client.get('/api/accounts');
  check(
    'accounts: the three names',
    accounts.map((a) => a.name).sort(),
    Object.keys(expected.accounts).sort(),
  );
  for (const account of accounts) {
    const want = expected.accounts[account.name];
    if (!want) continue;
    const label = `account ${account.name}`;
    check(`${label}: kind and bank`, [account.kind, account.bank], [want.kind, want.bank]);
    check(
      `${label}: opening + credits - debits = closing (expected constants)`,
      want.opening_paise + want.credit_paise - want.debit_paise,
      want.closing_paise,
    );
    const all = await client.get(`/api/transactions?account_id=${account.id}&limit=1`);
    const debit = await client.get(
      `/api/transactions?account_id=${account.id}&direction=debit&limit=1`,
    );
    const credit = await client.get(
      `/api/transactions?account_id=${account.id}&direction=credit&limit=1`,
    );
    check(
      `${label}: rows, debit and credit paise`,
      [all.total, debit.amount_paise, credit.amount_paise],
      [want.rows, want.debit_paise, want.credit_paise],
    );
    check(
      `${label}: newest row's printed balance is the closing balance`,
      all.items[0].balance_paise,
      want.closing_paise,
    );
    check(
      `${label}: balance shown`,
      account.snapshot && {
        date: account.snapshot.snapshot_date,
        balance_paise: account.snapshot.balance_paise,
      },
      want.snapshot,
    );
    check(
      `${label}: statements`,
      account.statements && {
        from: account.statements.period_from,
        to: account.statements.period_to,
        balance_check: account.statements.balance_check,
        behind: account.statements.behind,
      },
      want.statements,
    );
    check(`${label}: holder name status`, account.holder_name_status, want.holder_name_status);
    const s = await client.get(
      `/api/reports/summary?date_from=${expected.range.from}&date_to=${expected.range.to}&account_id=${account.id}`,
    );
    check(
      `${label}: spend, income, invested`,
      [s.expense.total_paise, s.income.total_paise, s.investment.invested.total_paise],
      [want.spend_paise, want.income_paise, want.invested_paise],
    );
  }

  const full = await client.get(
    `/api/reports/summary?date_from=${expected.range.from}&date_to=${expected.range.to}`,
  );
  check('headline: has imports', full.has_imports, true);
  check(
    'headline: spend',
    [full.expense.total_paise, full.expense.count],
    [h.spend_paise, h.spend_count],
  );
  check(
    'headline: income',
    [full.income.total_paise, full.income.count],
    [h.income_paise, h.income_count],
  );
  check(
    'headline: invested and redeemed',
    [
      full.investment.invested.total_paise,
      full.investment.invested.count,
      full.investment.redeemed.total_paise,
    ],
    [h.invested_paise, h.invested_count, h.redeemed_paise],
  );
  check(
    'headline: left out',
    [full.excluded.count, full.excluded.debit_paise, full.excluded.credit_paise],
    [h.left_out_count, h.left_out_debit_paise, h.left_out_credit_paise],
  );
  check(
    'headline: left over',
    full.income.total_paise - full.expense.total_paise - full.investment.invested.total_paise,
    h.left_over_paise,
  );
  check('headline: spend by category', byLabel(full.expense), h.spend_by_category);
  check('headline: income by category', byLabel(full.income), h.income_by_category);
  check('headline: left out lines', leftOut(full.excluded), [...h.left_out].sort(byReason));
  check(
    'headline: pending transfer',
    [full.pending.count, full.pending.amount_paise],
    [h.pending.count, h.pending.amount_paise],
  );
  check('headline: coverage gaps', missing(full.coverage), h.coverage);
  check('headline: no unknown categories', full.unknown_category, []);

  const novSummary = await client.get(
    `/api/reports/summary?date_from=${nov.from}&date_to=${nov.to}`,
  );
  check(
    'November: spend',
    [novSummary.expense.total_paise, novSummary.expense.count],
    [nov.spend_paise, nov.spend_count],
  );
  check(
    'November: income',
    [novSummary.income.total_paise, novSummary.income.count],
    [nov.income_paise, nov.income_count],
  );
  check('November: invested', novSummary.investment.invested.total_paise, nov.invested_paise);
  check(
    'November: left over',
    novSummary.income.total_paise -
      novSummary.expense.total_paise -
      novSummary.investment.invested.total_paise,
    nov.left_over_paise,
  );
  check('November: spend by category', byLabel(novSummary.expense), nov.spend_by_category);
  check('November: income by category', byLabel(novSummary.income), nov.income_by_category);
  check(
    'November: left out',
    {
      count: novSummary.excluded.count,
      debit_paise: novSummary.excluded.debit_paise,
      credit_paise: novSummary.excluded.credit_paise,
    },
    nov.left_out,
  );
  check('November: pending transfer', novSummary.pending, nov.pending);
  check(
    'November: Indian Bank coverage gap',
    missing(novSummary.coverage)['Demo Current (Indian Bank)'],
    nov.coverage_missing_for_indian_bank,
  );

  const octSummary = await client.get(
    `/api/reports/summary?date_from=${oct.from}&date_to=${oct.to}`,
  );
  check(
    'October: spend, income, invested',
    [
      octSummary.expense.total_paise,
      octSummary.income.total_paise,
      octSummary.investment.invested.total_paise,
    ],
    [oct.spend_paise, oct.income_paise, oct.invested_paise],
  );
  check(
    'October: left out',
    {
      count: octSummary.excluded.count,
      debit_paise: octSummary.excluded.debit_paise,
      credit_paise: octSummary.excluded.credit_paise,
    },
    oct.left_out,
  );
  check('October: pending transfer', octSummary.pending, oct.pending);
  check(
    'October: spend amount by category',
    Object.fromEntries(octSummary.expense.lines.map((l) => [l.label, l.amount_paise])),
    oct.spend_amount_by_category,
  );
  check(
    'change from October: spend',
    novSummary.expense.total_paise - octSummary.expense.total_paise,
    nov.change_from_october.spend_paise,
  );
  check(
    'change from October: income',
    novSummary.income.total_paise - octSummary.income.total_paise,
    nov.change_from_october.income_paise,
  );
  check(
    'change from October: invested',
    novSummary.investment.invested.total_paise - octSummary.investment.invested.total_paise,
    nov.change_from_october.invested_paise,
  );

  const monthly = await client.get(
    `/api/reports/monthly?date_from=${expected.range.from}&date_to=${expected.range.to}`,
  );
  check(
    'monthly series',
    monthly.months.map((m) => ({
      month: m.month,
      spend_paise: m.spend_paise,
      income_paise: m.income_paise,
      invested_paise: m.invested_paise,
    })),
    expected.monthly,
  );

  for (const f of expected.transactions) {
    const page = await client.get(`/api/transactions?limit=1${f.query ? '&' + f.query : ''}`);
    check(
      `transactions ${f.query || '(no filter)'}`,
      [page.total, page.amount_paise],
      [f.total, f.amount_paise],
    );
  }
  const uncategorised = await allTransactions(client, 'uncategorised=true');
  check(
    'uncategorised rows: debits and credits',
    [
      uncategorised.filter((r) => r.direction === 'debit').length,
      uncategorised.filter((r) => r.direction === 'credit').length,
    ],
    [expected.special_rows.uncategorised_debits, expected.special_rows.uncategorised_credits],
  );

  const flaggedWant = expected.special_rows.flagged;
  const flagged = (await client.get('/api/transactions?flagged=true')).items;
  check(
    'flagged row',
    flagged.length === 1 && {
      narration_starts: flagged[0].narration.startsWith(flaggedWant.narration_starts)
        ? flaggedWant.narration_starts
        : null,
      flags: flagged[0].flags,
      narration_length: flagged[0].narration.length,
      amount_paise: flagged[0].amount_paise,
    },
    flaggedWant,
  );
  const manualWant = expected.special_rows.manual_category;
  const manual = (await allTransactions(client)).filter((r) =>
    r.narration.startsWith(manualWant.narration_starts),
  );
  check(
    'manual category row',
    manual.length === 1 && {
      narration_starts: manualWant.narration_starts,
      category_key: manual[0].category_key,
      category_source: manual[0].category_source,
      amount_paise: manual[0].amount_paise,
    },
    manualWant,
  );
  check(
    'manual category is the only manual row',
    (await allTransactions(client)).filter((r) => r.category_source === 'manual').length,
    1,
  );
  const longPayee = (await client.get('/api/transactions?q=sunrise')).items;
  check(
    'long payee name',
    longPayee.length === 1 && { payee_name: longPayee[0].payee_name },
    expected.special_rows.long_payee,
  );

  const confirmed = await client.get('/api/transfers?status=confirmed');
  const suggested = await client.get('/api/transfers?status=suggested');
  const pair = (l) => ({
    amount_paise: l.amount_paise,
    score: l.score,
    debit_account: l.debit.account_name,
    credit_account: l.credit.account_name,
  });
  check('transfers: counts', suggested.counts, expected.transfers.counts);
  check(
    'transfers: confirmed pair',
    confirmed.items.length === 1 && pair(confirmed.items[0]),
    expected.transfers.confirmed,
  );
  check(
    'transfers: suggested pair',
    suggested.items.length === 1 && pair(suggested.items[0]),
    expected.transfers.suggested,
  );

  const recurring = await client.get('/api/recurring');
  check('recurring: total', recurring.total, expected.recurring.total);
  const key = (s) => `${s.account}/${s.party}`;
  check(
    'recurring: series (dates and states that depend on the server clock are not compared)',
    recurring.items
      .map((s) => ({
        party: s.party_name,
        account: s.account_name,
        direction: s.direction,
        cadence: s.cadence,
        due_day: s.due_day,
        amount_paise: s.expected_amount_paise,
        occurrences: s.occurrences,
        score: s.score,
        status: s.status,
      }))
      .sort((a, b) => key(a).localeCompare(key(b))),
    [...expected.recurring.series].sort((a, b) => key(a).localeCompare(key(b))),
  );
  check('waiting counts', await client.get('/api/waiting'), expected.waiting);
  check(
    'people',
    (await client.get('/api/people')).items.map((p) => ({ name: p.name, count: p.count })),
    expected.people,
  );

  const history = await client.get('/api/imports');
  check(
    'imports: three active, rows per file',
    history.map((i) => [i.status, i.rows_new]).sort(),
    expected.imports.map((i) => ['active', i.rows]).sort(),
  );
}

try {
  const options = parseArgs(process.argv.slice(2));
  const client = new Client(options.origin);
  if (options.checkOnly) await client.post('/api/auth/login', { password: options.password });
  else await seed(client, options.password);
  if (options.selfCheck) {
    await selfCheck(client);
    const failed = results.filter((ok) => !ok).length;
    console.log(`\nSelf-check: ${results.length - failed} passed, ${failed} failed`);
    if (failed) process.exitCode = 1;
  }
} catch (error) {
  console.error(`seed failed: ${error.message}`);
  process.exitCode = 1;
}
