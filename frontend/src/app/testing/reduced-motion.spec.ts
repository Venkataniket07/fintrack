import { readdirSync, readFileSync } from 'node:fs';

// Under prefers-reduced-motion, opacity and colour changes stay (they are feedback) and movement goes.
// A global rule cannot do that without !important, so each stylesheet that moves something says how it
// stops moving.
const MOVES =
  /transition:[^;]*\b(?:transform|flex-grow|width|left|stroke-dash\w+)\b|transition-property:[^;]*\btransform\b/;

function stylesheets(dir: string, root = dir): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = `${dir}/${entry.name}`;
    if (entry.isDirectory()) return stylesheets(path, root);
    return entry.name.endsWith('.scss') ? [path.slice(root.length + 1)] : [];
  });
}

describe('reduced motion', () => {
  const root = `${process.cwd()}/src`;
  const files = stylesheets(root);
  const text = (file: string) => readFileSync(`${root}/${file}`, 'utf8');

  it('has no global kill switch', () => {
    expect(text('styles.scss')).not.toMatch(/!important/);
  });

  it('is handled in every stylesheet that moves something', () => {
    const unhandled = files.filter(
      (file) => MOVES.test(text(file)) && !text(file).includes('prefers-reduced-motion'),
    );
    expect(unhandled).toEqual([]);
  });
});
