import { readdirSync, readFileSync } from 'node:fs';

const root = `${process.cwd()}/src`;

function sources(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = `${dir}/${entry.name}`;
    if (entry.isDirectory()) return sources(path);
    return /\.(scss|ts)$/.test(entry.name) && !entry.name.endsWith('.spec.ts') ? [path] : [];
  });
}

const read = (file: string) => readFileSync(`${root}/${file}`, 'utf8');

// The yellow is the brand, the primary action and the current period. The pressed state of a choice, the
// focus ring are not those, so they stay neutral; a score bar has its own colours, by strength.
describe('where the accent colour is used', () => {
  it('draws no focus ring in the accent', () => {
    const rings = sources(root).filter((f) => /outline:[^;]*--ft-accent/.test(readFileSync(f, 'utf8')));
    expect(rings).toEqual([]);
  });

  it('steps a primary button to a darker yellow on hover, not a brighter one', () => {
    const all = sources(root).filter((f) => readFileSync(f, 'utf8').includes('brightness('));
    expect(all).toEqual([]);
    expect(read('styles/_controls.scss')).toMatch(/&\.primary\s*\{[\s\S]*?--ft-accent-hover/);
    expect(read('app/shared/empty-state.ts')).toContain('--ft-accent-hover');
  });

  it('shows a pressed chip as a selected fill with a yellow edge, and its count in yellow', () => {
    const css = read('styles/_controls.scss');
    const pressed = css.match(/&\[aria-pressed='true'\]\s*\{([^}]*)\}/)?.[1] ?? '';
    expect(pressed).toContain('border-color: var(--ft-accent)');
    expect(pressed).toContain('background: var(--ft-selected)');
    expect(pressed).not.toContain('background: var(--ft-accent)');
    const count = css.match(/&\[aria-pressed='true'\] \.cnt\s*\{([^}]*)\}/)?.[1] ?? '';
    expect(count).toContain('background: var(--ft-accent)');
    expect(count).toContain('color: var(--ft-on-accent)');
  });

  it('marks a warning, a flag or a box that asks for a decision in the warn colour, not the accent', () => {
    const stripes = sources(root).filter((f) => /(?:border-left|inset)[^;]*3px[^;]*--ft-accent/.test(readFileSync(f, 'utf8')));
    expect(stripes).toEqual([]);
    for (const file of ['app/session-warning.scss', 'app/shared/tx-detail/tx-note.scss', 'app/shared/tx-detail/tx-detail.scss', 'app/shared/tx-list/tx-list.scss']) {
      expect(read(file)).not.toContain('var(--ft-accent)');
    }
    expect(read('app/app.scss')).not.toMatch(/\.rules-banner\s*\{[^}]*--ft-accent/);
  });

  it('keeps the active navigation icon neutral', () => {
    expect(read('app/shared/nav-links.ts')).not.toContain('--ft-accent');
  });

  it('draws a score bar by how strong the score is, in one place and not in the yellow', () => {
    const controls = read('styles/_controls.scss');
    expect(controls).toMatch(/\[data-strength='high'\]\s*\{[^}]*--ft-income/);
    expect(controls).toMatch(/\[data-strength='mid'\]\s*\{[^}]*--ft-warn/);
    expect(controls).toMatch(/\.meter\s*>\s*i\s*\{[^}]*--ft-text-2/);
    for (const file of [
      'app/pages/transfers/transfers.scss',
      'app/pages/people/people.scss',
      'app/pages/people/merge-review.scss',
    ]) {
      const scss = read(file);
      expect(scss).not.toContain('var(--ft-accent)');
      expect(scss).not.toMatch(/\bi\s*\{[^}]*background/);
    }
  });
});

// The CDK sets its own max-height of 100% on the pane with the same weight as `.ft-dialog`, and its rule is read
// later, so the popup needs a rule of two classes to keep its 16px margin and scroll inside.
describe('the popup panel', () => {
  it('is held to the screen less 32px by a rule that beats the CDK pane', () => {
    expect(read('styles/_controls.scss')).toMatch(
      /@media \(min-width: 601px\)\s*\{\s*\.cdk-overlay-pane\.ft-dialog\s*\{\s*max-height: calc\(100dvh - 32px\);/,
    );
  });
});

// A button is a pill. A field, a row and a menu item keep their own corners.
describe('the shape of a button', () => {
  const pill = /border-radius:\s*var\(--ft-radius-control\)/;

  it('is a pill in the shared button rule and in every link or button drawn like one', () => {
    expect(read('styles/_controls.scss').match(/^button\s*\{[^}]*?border-radius:[^;]*;/m)?.[0]).toMatch(pill);
    for (const file of [
      'app/pages/dashboard/dash-left-out.scss',
      'app/pages/history/history-detail.scss',
      'app/shared/tx-detail/tx-transfer-suggestion.scss',
      'app/shared/empty-state.ts',
    ]) {
      const css = read(file);
      expect(css, file).toMatch(pill);
      expect(css, file).not.toMatch(/border-radius:\s*8px/);
    }
  });
});
