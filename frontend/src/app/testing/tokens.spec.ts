import { readFileSync } from 'node:fs';

const css = readFileSync(`${process.cwd()}/src/styles.scss`, 'utf8');

function token(name: string): string {
  const own = css.match(new RegExp(`--ft-${name}:\\s*([^;]+);`));
  if (!own) throw new Error(`--ft-${name} is not defined`);
  const alias = own[1].trim().match(/^var\(--ft-([a-z0-9-]+)\)$/);
  return alias ? token(alias[1]) : own[1].trim();
}

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5]
    .map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(token(a)), luminance(token(b))].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

// Text needs 4.5:1, the edge of a control or a marker needs 3:1 (WCAG 1.4.3 and 1.4.11).
const TEXT: [string, string[]][] = [
  ['text', ['ground', 'card', 'raised', 'selected']],
  ['text-2', ['ground', 'card', 'raised', 'selected']],
  ['muted', ['ground', 'card', 'raised', 'selected']],
  ['select', ['card', 'raised', 'selected']],
  ['income', ['card', 'raised', 'selected', 'pill-pos-bg']],
  ['warn', ['card', 'raised', 'selected', 'pill-warn-bg']],
  ['on-accent', ['accent']],
  ['pill-neg-ink', ['pill-neg-bg']],
  ['pill-neutral-ink', ['pill-neutral-bg']],
  // Red is for the amount and the word on the page and the card; on a lighter fill it fails, so the
  // pill carries its own lighter ink.
  ['expense', ['ground', 'card']],
];
const EDGES: [string, string[]][] = [
  ['control', ['ground', 'card', 'raised']],
  ['accent', ['ground', 'card']],
  ['expense', ['raised', 'selected']],
];

describe('colour tokens', () => {
  for (const [ink, grounds] of TEXT) {
    for (const ground of grounds) {
      it(`${ink} on ${ground} reads at 4.5:1`, () => {
        expect(contrast(ink, ground)).toBeGreaterThanOrEqual(4.5);
      });
    }
  }

  for (const [edge, grounds] of EDGES) {
    for (const ground of grounds) {
      it(`${edge} against ${ground} shows at 3:1`, () => {
        expect(contrast(edge, ground)).toBeGreaterThanOrEqual(3);
      });
    }
  }

  it('keeps one job per colour: blue only for the selected data', () => {
    const blue = token('select');
    const others = [
      'accent',
      'warn',
      'income',
      'expense',
      'transfer',
      'healthy',
      'text-2',
      'muted',
    ];
    expect(others.map(token)).not.toContain(blue);
  });
});

describe('type, spacing and motion tokens', () => {
  it('sets the seven text sizes', () => {
    const sizes = ['small', 'label', 'body', 'section', 'title', 'kpi', 'lead'].map((n) =>
      token(`fs-${n}`),
    );
    expect(sizes).toEqual(['12px', '13px', '14px', '16px', '20px', '24px', '32px']);
  });

  it('gives each text size a line height on the 4 px grid', () => {
    for (const n of ['small', 'label', 'body', 'section', 'title', 'kpi', 'lead']) {
      expect(parseInt(token(`lh-${n}`), 10) % 4).toBe(0);
    }
  });

  it('sets the spacing steps from 4 to 48 px', () => {
    const steps = [1, 2, 3, 4, 5, 6, 8, 10, 12].map((n) => token(`space-${n}`));
    expect(steps).toEqual(['4px', '8px', '12px', '16px', '20px', '24px', '32px', '40px', '48px']);
  });

  it('sets the three motion lengths and one easing curve', () => {
    expect(['fast', 'base', 'slow'].map((n) => token(`dur-${n}`))).toEqual([
      '120ms',
      '200ms',
      '300ms',
    ]);
    expect(token('ease')).toMatch(/^cubic-bezier\(/);
  });
});
