// Contrast check for the dark --ft-* tokens: WCAG 2.x ratios, no dependencies.
// Usage: node scripts/contrast.mjs [--self-test] [--styles <path to styles.scss>]
// Exit 0: every pair passes or is a listed known failure. Exit 1: a new failure, a listed failure that
// now passes, a missing token or a failed self-test.
import { readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const DEFAULT_STYLES = resolve(here, '../src/styles.scss');

// WCAG 2.x, https://www.w3.org/TR/WCAG21/#dfn-relative-luminance
function channel(v) {
  const s = v / 255;
  return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
}

function parseHex(hex) {
  const m = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(hex.trim());
  if (!m) return null;
  let h = m[1];
  if (h.length === 3) h = [...h].map((c) => c + c).join('');
  return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
}

export function luminance(hex) {
  const rgb = parseHex(hex);
  if (!rgb) throw new Error(`not a plain hex colour: ${hex}`);
  const [r, g, b] = rgb.map(channel);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function ratio(a, b) {
  const la = luminance(a);
  const lb = luminance(b);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

function selfTest() {
  const cases = [
    ['#000000', '#ffffff', 21, 0.001],
    ['#ffffff', '#ffffff', 1, 0.001],
    ['#777777', '#ffffff', 4.48, 0.01],
    ['#767676', '#ffffff', 4.54, 0.01],
    ['#fff', '#000', 21, 0.001],
    ['#757575', '#080808', 4.35, 0.005],
    ['#757575', '#1b1b1b', 3.74, 0.005],
  ];
  let bad = 0;
  for (const [a, b, want, tol] of cases) {
    const got = ratio(a, b);
    if (!(Math.abs(got - want) <= tol)) {
      console.error(`self-test FAIL ${a} on ${b}: got ${got}, want ${want}`);
      bad++;
    }
  }
  if (bad === 0) console.log(`self-test: ${cases.length} known ratios match`);
  return bad === 0;
}

// The first html or :root rule is the dark theme; the app has no other.
function darkBlock(scss) {
  const text = scss.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\/\/[^\n]*/g, '');
  const open = /(?:^|\n)\s*(?:html|:root)\s*\{/.exec(text);
  if (!open) throw new Error('no html or :root block found');
  let depth = 1;
  let i = open.index + open[0].length;
  const start = i;
  for (; i < text.length && depth > 0; i++) {
    if (text[i] === '{') depth++;
    else if (text[i] === '}') depth--;
  }
  return text.slice(start, i - 1);
}

// name -> { value, hex } where hex is null when the value is not a plain hex.
export function parseTokens(scss) {
  const tokens = new Map();
  for (const m of darkBlock(scss).matchAll(/(--ft-[\w-]+)\s*:\s*([^;]+);/g)) {
    const value = m[2].trim();
    tokens.set(m[1].slice(5), { value, hex: parseHex(value) ? value : null });
  }
  return tokens;
}

// The ::placeholder rule decides which token the placeholder uses.
function placeholderToken(dropdownScss) {
  const m = /::placeholder\s*\{[^}]*?color:\s*var\(--ft-([\w-]+)\)/.exec(dropdownScss);
  return m ? m[1] : null;
}

const SURFACES = ['ground', 'card', 'raised', 'selected', 'sidebar'];
const TEXT = 4.5;
const EDGE = 3;

// Pairs in today's token names. fg is the token that is drawn, on each surface.
const PAIRS = [
  { name: 'text', fg: 'text', on: SURFACES, min: TEXT },
  { name: 'text-2', fg: 'text-2', on: SURFACES, min: TEXT },
  { name: 'muted', fg: 'muted', on: SURFACES, min: TEXT },
  { name: 'accent as text', fg: 'accent', on: SURFACES, min: TEXT },
  { name: 'income', fg: 'income', on: SURFACES, min: TEXT },
  { name: 'expense', fg: 'expense', on: SURFACES, min: TEXT },
  { name: 'warn', fg: 'warn', on: SURFACES, min: TEXT },
  { name: 'on-accent on accent', fg: 'on-accent', on: ['accent'], min: TEXT },
  { name: 'pill negative', fg: 'pill-neg-ink', on: ['pill-neg-bg'], min: TEXT },
  { name: 'control edge', fg: 'control', on: SURFACES, min: EDGE },
  { name: 'focus ring (text token)', fg: 'text', on: SURFACES, min: EDGE },
];

// Known failures today, keyed "foreground|background", with the ratio measured when listed.
// The audit's placeholder failures (4.35 on the ground, 3.74 on the card, for #757575) no longer exist:
// the placeholder now uses the muted token, which passes. The self-test still reproduces those numbers.
const EXPECTED_FAIL = new Map([['expense|selected', 4.25]]);

// Colours that are not token pairs, so they are listed and not computed.
const MANUAL = [
  [
    'past-month bar, default',
    'src/app/pages/dashboard/dash-trend.scss `.bar` (color-mix of control 55% and card)',
  ],
  ['past-month bar, `.before`', 'src/app/pages/dashboard/dash-trend.scss `.bar.before` (selected)'],
  ['past-month bar, `.part`', 'src/app/pages/dashboard/dash-trend.scss `.bar.part` (opacity 0.6)'],
  [
    'category ring and bar steps',
    'src/app/pages/dashboard/dash-categories.ts (color-mix of a kind colour and card)',
  ],
  ['spend split segments', 'src/app/pages/dashboard/dash-kpis.ts (kind and control tokens)'],
  ['pill inks other than negative', 'set per component (accounts, recurring, rules, tx-list scss)'],
  [
    'placeholder of inputs without a ::placeholder rule',
    'only the dropdown search sets one (styles/_dropdown.scss); every other input uses the browser default, so measure its computed colour in the browser spec',
  ],
  [
    'kind and category colours',
    'src/styles.scss --ft-kind-*, --ft-cat-*, --ft-other (charts, not text)',
  ],
];

function parseArgs(argv) {
  const opts = { selfTestOnly: false, styles: DEFAULT_STYLES };
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === '--self-test') opts.selfTestOnly = true;
    else if (argv[i] === '--styles') opts.styles = resolve(argv[++i] ?? '');
    else throw new Error(`unknown argument: ${argv[i]}`);
  }
  return opts;
}

function table(rows) {
  const widths = rows[0].map((_, c) => Math.max(...rows.map((r) => String(r[c]).length)));
  return rows
    .map((r) =>
      r
        .map((cell, c) => String(cell).padEnd(widths[c]))
        .join('  ')
        .trimEnd(),
    )
    .join('\n');
}

function check(stylesPath) {
  const tokens = parseTokens(readFileSync(stylesPath, 'utf8'));
  const problems = [];
  const unresolved = new Map();
  const rows = [['pair', 'foreground', 'background', 'ratio', 'threshold', 'result']];
  const counts = { pass: 0, fail: 0, expected: 0 };

  let dropdown = '';
  try {
    dropdown = readFileSync(join(dirname(stylesPath), 'styles', '_dropdown.scss'), 'utf8');
  } catch {
    // reported below as a missing placeholder rule
  }
  const placeholder = placeholderToken(dropdown);
  const pairs = [...PAIRS];
  if (placeholder) pairs.push({ name: 'placeholder', fg: placeholder, on: SURFACES, min: TEXT });
  else problems.push('no ::placeholder colour found in styles/_dropdown.scss');

  const lookup = (name) => {
    const t = tokens.get(name);
    if (!t) {
      problems.push(`token --ft-${name} not found in ${stylesPath}`);
      return null;
    }
    if (!t.hex) {
      unresolved.set(name, t.value);
      return null;
    }
    return t.hex;
  };

  for (const p of pairs) {
    const fg = lookup(p.fg);
    for (const bgName of p.on) {
      const bg = lookup(bgName);
      if (!fg || !bg) continue;
      const r = ratio(fg, bg);
      const shown = r.toFixed(2);
      const key = `${p.fg}|${bgName}`;
      const listed = EXPECTED_FAIL.get(key);
      const passes = r >= p.min;
      let result;
      if (passes && listed === undefined) {
        result = 'pass';
        counts.pass++;
      } else if (passes) {
        result = 'PASSES NOW: remove it from the expected-fail list';
        counts.fail++;
        problems.push(`${key} is on the expected-fail list but now passes (${shown})`);
      } else if (listed !== undefined) {
        result = `expected fail (listed ${listed.toFixed(2)})`;
        counts.expected++;
      } else {
        result = 'FAIL';
        counts.fail++;
        problems.push(`${key} fails: ${shown} < ${p.min}`);
      }
      rows.push([p.name, `${p.fg} ${fg}`, `${bgName} ${bg}`, `${shown}:1`, `${p.min}:1`, result]);
    }
  }

  for (const key of EXPECTED_FAIL.keys()) {
    if (!rows.some((r) => `${r[1].split(' ')[0]}|${r[2].split(' ')[0]}` === key)) {
      problems.push(`${key} is on the expected-fail list but is not evaluated`);
    }
  }

  const out = [table(rows), ''];
  out.push('Not resolvable (not a plain hex; never guessed):');
  if (unresolved.size === 0) out.push('  none');
  for (const [name, value] of unresolved) out.push(`  --ft-${name}: ${value}`);
  out.push('', 'Manual (not token pairs; check by eye or in the browser):');
  for (const [what, where] of MANUAL) out.push(`  ${what}: ${where}`);
  out.push('');
  for (const p of problems) out.push(`ERROR: ${p}`);
  out.push(
    `Summary: ${counts.pass} pass, ${counts.expected} expected fail, ${counts.fail} unexpected, ` +
      `${unresolved.size} not resolvable, ${MANUAL.length} manual: ${problems.length === 0 ? 'OK' : 'FAILED'}`,
  );
  console.log(out.join('\n'));
  return problems.length === 0;
}

function main() {
  let opts;
  try {
    opts = parseArgs(process.argv.slice(2));
  } catch (e) {
    console.error(e.message);
    return 1;
  }
  if (!selfTest()) return 1;
  if (opts.selfTestOnly) return 0;
  console.log('');
  try {
    return check(opts.styles) ? 0 : 1;
  } catch (e) {
    console.error(e.message);
    return 1;
  }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  process.exitCode = main();
}
