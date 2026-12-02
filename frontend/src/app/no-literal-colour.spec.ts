import { readdirSync, readFileSync } from 'node:fs';

// Colours come from the --ft-* tokens in styles.scss, so a hex literal in a component
// stylesheet is a token that was bypassed.
const HEX =
  /(?<![\w&#-])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{4}|[0-9a-fA-F]{3})(?![\w-])/g;

// Blank comments out but keep every newline, so reported line numbers stay true.
// A `//` right after `:` or `(` is a URL scheme, not a comment.
function withoutComments(text: string): string {
  return text
    .replace(/\/\*[\s\S]*?\*\//g, (m) => m.replace(/[^\n]/g, ' '))
    .replace(
      /(^|[^:(])\/\/[^\n]*/g,
      (m, lead: string) => lead + ' '.repeat(m.length - lead.length),
    );
}

/** 1-based line numbers of hex colour literals. An id selector (`#main-nav {`, `#fade {`) and `url(#clip)` are not colours. */
function hexColourLines(text: string): number[] {
  const lines: number[] = [];
  withoutComments(text)
    .split('\n')
    .forEach((line, index) => {
      for (const match of line.matchAll(HEX)) {
        const before = line.slice(0, match.index);
        const after = line.slice(match.index + match[0].length);
        if (/url\(\s*["']?$/.test(before)) continue;
        if (/^\s*\{/.test(after)) continue;
        lines.push(index + 1);
        break;
      }
    });
  return lines;
}

function scssFiles(dir: string, root = dir): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = `${dir}/${entry.name}`;
    if (entry.isDirectory()) return scssFiles(path, root);
    return entry.name.endsWith('.scss') ? [path.slice(root.length + 1)] : [];
  });
}

/** `file:line` for each hex literal in the given files. */
function literalColours(files: Record<string, string>): string[] {
  return Object.keys(files)
    .sort()
    .flatMap((file) => hexColourLines(files[file]).map((line) => `${file}:${line}`));
}

describe('no literal colour in component styles', () => {
  describe('the matcher', () => {
    it.each(['#fff', '#FFFFFF', '#ffffff80', '#abcd', '#A1B2C3D4'])('flags %s', (hex) => {
      expect(hexColourLines(`a { color: ${hex}; }`)).toEqual([1]);
    });

    it.each([
      ['an id selector', '#main-nav { }'],
      ['an id selector that looks like hex', '#fade { }'],
      ['a nested id selector', '  &:hover #main { color: var(--ft-ink); }'],
      ['a url fragment', 'a { fill: url(#clip); }'],
      ['a quoted url fragment', "a { clip-path: url('#clip'); }"],
      ['a five-digit run', 'a { z: #12345; }'],
      ['a seven-digit run', 'a { z: #1234567; }'],
      ['a hex-looking prefix of a longer name', 'a { z: #abc-def; }'],
      ['an html entity', 'a::after { content: "&#8377;"; }'],
      ['a line comment', '// was #fff'],
      ['a block comment', '/* was #ffffff */'],
      ['a token reference', 'a { color: var(--ft-ink); }'],
    ])('does not flag %s', (_name, css) => {
      expect(hexColourLines(css)).toEqual([]);
    });

    it('reports the true line after a multi-line comment', () => {
      expect(hexColourLines('/* one\n two */\na {\n  color: #fff;\n}')).toEqual([4]);
    });

    it('still flags a literal after a url with a scheme', () => {
      expect(hexColourLines('a { background: url(http://x.test/a.png) #fff; }')).toEqual([1]);
    });
  });

  it('lists file:line for every literal it finds', () => {
    const found = literalColours({
      'b/dirty.scss': 'a {\n  color: #fff;\n  fill: url(#clip);\n  border-color: #00000080;\n}\n',
      'a/clean.scss': 'a { color: var(--ft-ink); }\n',
    });
    expect(found).toEqual(['b/dirty.scss:2', 'b/dirty.scss:4']);
  });

  it('has none in src/app', () => {
    const root = `${process.cwd()}/src/app`;
    const names = scssFiles(root);
    expect(names.length, `no .scss files found under ${root}`).toBeGreaterThan(0);
    const files = Object.fromEntries(
      names.map((name) => [name, readFileSync(`${root}/${name}`, 'utf8')]),
    );
    const found = literalColours(files);
    expect(found, `hex colour literals (use a --ft-* token):\n${found.join('\n')}`).toEqual([]);
  });
});
