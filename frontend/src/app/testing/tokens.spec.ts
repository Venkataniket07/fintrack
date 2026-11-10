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
  ['accent', ['ground', 'card', 'raised', 'selected']],
  ['kind-income', ['ground', 'card', 'raised', 'selected']],
  ['kind-invest', ['ground', 'card', 'raised', 'selected']],
  ['kind-spend', ['ground', 'card', 'raised', 'selected']],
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
  ['income', ['selected']],
  ['warn', ['selected']],
  ['text-2', ['selected']],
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

  it('has no blue select colour: a kind of figure has its own hue instead', () => {
    expect(css).not.toMatch(/--ft-select:/);
  });

  it('gives income, investments and spends three different hues, none of them the accent or a status colour', () => {
    const kinds = ['kind-income', 'kind-invest', 'kind-spend'].map(token);
    const others = ['accent', 'income', 'expense', 'warn'].map(token);
    expect(new Set(kinds).size).toBe(3);
    for (const k of kinds) expect(others).not.toContain(k);
  });

  it('keeps every category colour apart from the accent and the kind hues', () => {
    const taken = ['accent', 'kind-income', 'kind-invest', 'kind-spend'].map(token);
    const cats = [...css.matchAll(/--ft-cat-[a-z]+:\s*(#[0-9a-f]{6});/gi)].map((m) => m[1].toLowerCase());
    expect(cats.length).toBe(7);
    for (const c of cats) expect(taken).not.toContain(c);
  });

  it('keeps the surfaces and greys neutral, with no colour cast', () => {
    for (const name of ['ground', 'card', 'raised', 'selected', 'border', 'control', 'text', 'text-2', 'muted', 'other']) {
      const hex = token(name);
      expect(hex.slice(1, 3)).toBe(hex.slice(3, 5));
      expect(hex.slice(3, 5)).toBe(hex.slice(5, 7));
    }
  });

  it('draws the rest of a ring (Other) at 3:1 on the card, so its part and dots can be seen', () => {
    expect(contrast('other', 'card')).toBeGreaterThanOrEqual(3);
  });

  it('keeps the status colours apart from the accent and from each other', () => {
    const status = ['income', 'expense', 'warn'].map(token);
    expect(new Set([...status, token('accent')]).size).toBe(4);
  });

  it('reads body text at 7:1 on every surface', () => {
    for (const ground of ['ground', 'card', 'raised', 'selected']) {
      expect(contrast('text', ground)).toBeGreaterThanOrEqual(7);
      expect(contrast('text-2', ground)).toBeGreaterThanOrEqual(4.5);
    }
    expect(contrast('text-2', 'card')).toBeGreaterThanOrEqual(7);
  });

  it('lifts each surface off the one below it', () => {
    expect(contrast('card', 'ground')).toBeGreaterThanOrEqual(1.15);
    expect(contrast('raised', 'card')).toBeGreaterThanOrEqual(1.1);
    expect(contrast('selected', 'raised')).toBeGreaterThanOrEqual(1.1);
  });

  it('keeps the edge of a control at 3.5:1 on the card', () => {
    expect(contrast('control', 'card')).toBeGreaterThanOrEqual(3.5);
  });

  it('gives a spend 4.5:1 in the expense red on the card', () => {
    expect(contrast('expense', 'card')).toBeGreaterThanOrEqual(4.5);
  });
});

describe('type, spacing and motion tokens', () => {
  it('sets the seven text sizes', () => {
    const sizes = ['small', 'label', 'body', 'section', 'title', 'kpi', 'lead'].map((n) =>
      token(`fs-${n}`),
    );
    expect(sizes).toEqual(['13px', '14px', '16px', '18px', '22px', '26px', '34px']);
  });

  it('keeps the smallest text at 13 px and body text at 16 px, so it reads at a glance', () => {
    expect(parseInt(token('fs-small'), 10)).toBeGreaterThanOrEqual(13);
    expect(parseInt(token('fs-body'), 10)).toBeGreaterThanOrEqual(16);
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
