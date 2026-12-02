import { readdirSync, readFileSync } from 'node:fs';

const SRC = `${process.cwd()}/src`;

// The tokens live in styles/tokens/*.scss; styles.scss holds the base element rules.
const FILES = [
  'styles.scss',
  ...readdirSync(`${SRC}/styles/tokens`, { withFileTypes: true })
    .filter((entry) => entry.name.endsWith('.scss'))
    .map((entry) => `styles/tokens/${entry.name}`),
];

/** Every token definition, as source text. */
export const tokenCss = FILES.map((file) => readFileSync(`${SRC}/${file}`, 'utf8')).join('\n');

/** The value of `--ft-<name>`, following `var(--ft-…)` aliases to the end. */
export function token(name: string): string {
  const own = tokenCss.match(new RegExp(`--ft-${name}:\s*([^;]+);`));
  if (!own) throw new Error(`--ft-${name} is not defined`);
  const alias = own[1].trim().match(/^var\(--ft-([a-z0-9-]+)\)$/);
  return alias ? token(alias[1]) : own[1].trim();
}
