import { readdirSync, readFileSync } from 'node:fs';

// styles.scss is where the type variables are defined.
const DEFINES_THE_SIZES = 'styles.scss';
const RAW_PX = /font-size:\s*[0-9.]+px/;

function sources(dir: string, root = dir): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = `${dir}/${entry.name}`;
    if (entry.isDirectory()) return sources(path, root);
    const keep = /\.(scss|ts)$/.test(entry.name) && !entry.name.endsWith('.spec.ts');
    return keep ? [path.slice(root.length + 1)] : [];
  });
}

// Text sizes come from the type variables, so one change moves every page.
describe('font sizes in the styles', () => {
  it('sets no raw px size outside the file that defines them', () => {
    const root = `${process.cwd()}/src`;
    const raw = sources(root).filter(
      (file) => file !== DEFINES_THE_SIZES && RAW_PX.test(readFileSync(`${root}/${file}`, 'utf8')),
    );
    expect(raw).toEqual([]);
  });
});
