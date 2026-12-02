// Contrast check for the dark --ft-* tokens: WCAG 2.x ratios, no dependencies.
// Reads styles.scss and styles/tokens/*.scss, and follows var(--ft-…) aliases to a hex.
// Usage: node scripts/contrast.mjs [--self-test] [--styles <path to styles.scss>]
// Exit 0: every pair passes or is a listed known failure. Exit 1: a new failure, a listed failure that
// now passes, a missing token or a failed self-test.
import { readdirSync, readFileSync } from 'node:fs';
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

// Every html or :root rule: the app is dark only, so they all define the one theme.
function darkBlocks(scss) {
  const text = scss.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\/\/[^\n]*/g, '');
  const blocks = [];
  const open = /(?:^|\n)\s*(?:html|:root)\s*\{/g;
  let m;
  while ((m = open.exec(text))) {
    let depth = 1;
    let i = open.lastIndex;
    const start = i;
    for (; i < text.length && depth > 0; i++) {
      if (text[i] === '{') depth++;
      else if (text[i] === '}') depth--;
    }
    blocks.push(text.slice(start, i - 1));
    open.lastIndex = i;
  }
  if (blocks.length === 0) throw new Error('no html or :root block found');
  return blocks;
}

// name -> { value, hex }; hex follows var(--ft-…) aliases and is null when the end is not a plain hex.
export function parseTokens(scss) {
  const raw = new Map();
  for (const block of darkBlocks(scss)) {
    for (const m of block.matchAll(/(--ft-[\w-]+)\s*:\s*([^;]+);/g))
      raw.set(m[1].slice(5), m[2].trim());
  }
  const resolve = (name, seen = new Set()) => {
    const value = raw.get(name);
    if (value === undefined || seen.has(name)) return null;
    const alias = /^var\(--ft-([\w-]+)\)$/.exec(value);
    return alias ? resolve(alias[1], seen.add(name)) : parseHex(value) ? value : null;
  };
  const tokens = new Map();
  for (const [name, value] of raw) tokens.set(name, { value, hex: resolve(name) });
  return tokens;
}

// styles.scss and every file in styles/tokens, as one source.
function tokenSource(stylesPath) {
  const dir = join(dirname(stylesPath), 'styles', 'tokens');
  const parts = [readFileSync(stylesPath, 'utf8')];
  for (const file of readdirSync(dir).sort()) {
    if (file.endsWith('.scss')) parts.push(readFileSync(join(dir, file), 'utf8'));
  }
  return parts.join('\n');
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
  { name: 'chart neutral', fg: 'chart-neutral', on: ['card'], min: EDGE },
  { name: 'focus ring (text token)', fg: 'text', on: SURFACES, min: EDGE },
];

// The semantic tier (design-system section 9), on its four surfaces.
const SEMANTIC_SURFACES = ['surface-canvas', 'surface-1', 'surface-2', 'surface-3'];
const SEMANTIC_PAIRS = [
  { name: 'text-1', fg: 'text-1', on: SEMANTIC_SURFACES, min: TEXT },
  { name: 'text-2', fg: 'text-2', on: SEMANTIC_SURFACES, min: TEXT },
  { name: 'text-2 approved value', fg: 'p-paper-200', on: SEMANTIC_SURFACES, min: TEXT },
  { name: 'warn', fg: 'warn', on: SEMANTIC_SURFACES, min: TEXT },
  { name: 'warn approved value', fg: 'p-orange-300', on: SEMANTIC_SURFACES, min: TEXT },
  { name: 'text-3', fg: 'text-3', on: SEMANTIC_SURFACES, min: TEXT },
  { name: 'placeholder', fg: 'placeholder', on: SEMANTIC_SURFACES, min: TEXT },
  { name: 'action as text', fg: 'action', on: SEMANTIC_SURFACES, min: TEXT },
  { name: 'action-on on action', fg: 'action-on', on: ['action'], min: TEXT },
  { name: 'pos', fg: 'pos', on: SEMANTIC_SURFACES, min: TEXT },
  { name: 'neg', fg: 'neg', on: SEMANTIC_SURFACES, min: TEXT },
  { name: 'edge', fg: 'edge', on: SEMANTIC_SURFACES, min: EDGE },
  { name: 'focus ring', fg: 'focus', on: SEMANTIC_SURFACES, min: EDGE },
  { name: 'chart neutral (semantic)', fg: 'chart-neutral', on: ['surface-1'], min: EDGE },
  ...[1, 2, 3, 4, 5, 6].map((n) => ({
    name: `category slot ${n}`,
    fg: `cat-${n}`,
    on: SEMANTIC_SURFACES.slice(0, 3),
    min: EDGE,
  })),
  { name: 'category other', fg: 'cat-other', on: SEMANTIC_SURFACES.slice(0, 3), min: EDGE },
];

// Known failures, keyed "foreground|background", with the ratio measured when listed. None today.
const EXPECTED_FAIL = new Map();

// Colours that are not token pairs, so they are listed and not computed.
const MANUAL = [
  [
    'category ring and bar steps',
    'src/app/pages/dashboard/dash-categories.ts (color-mix of a kind colour and card)',
  ],
  ['spend split segments', 'src/app/pages/dashboard/dash-kpis.ts (kind and control tokens)'],
  ['pill inks other than negative', 'set per component (accounts, recurring, rules, tx-list scss)'],
  ['kind and category colours', 'styles/tokens --ft-kind-*, --ft-other (charts, not text)'],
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
  const tokens = parseTokens(tokenSource(stylesPath));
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
  const pairs = [...PAIRS, ...SEMANTIC_PAIRS];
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
