import { readFileSync } from 'node:fs';

// The buttons that were 24 to 32 px tall, each named by the rule that sets its height. A button must be
// at least 36 px so a finger or a pointer hits it; the rule uses the control-height variable.
const PLACES: [file: string, path: string[]][] = [
  ['styles/_controls.scss', ['button', '&.link']],
  ['styles/_controls.scss', ['button', '&.small']],
  ['styles/_controls.scss', ['button', '&.chip']],
  ['app/pages/history/history.scss', ['button.open']],
  ['app/pages/dashboard/dash-categories.scss', ['.linkbtn']],
  ['app/pages/dashboard/dash-categories.scss', ['button.quiet', '&.small']],
  ['app/pages/dashboard/dash-left-out.scss', ['.linkbtn']],
  ['app/pages/people/people.scss', ['.row-actions', 'button']],
];

// The text inside the braces of the rule at the end of the path, found by counting braces.
function rule(css: string, path: string[]): string {
  let text = css;
  for (const selector of path) {
    const escaped = selector.replace(/[.&[\]]/g, (c) => `\\${c}`);
    const start = text.search(new RegExp(String.raw`^\s*${escaped}\s*\{`, 'm'));
    if (start < 0) throw new Error(`no rule ${selector}`);
    const open = text.indexOf('{', start);
    let depth = 0;
    let end = open;
    do {
      if (text[end] === '{') depth++;
      if (text[end] === '}') depth--;
      end++;
    } while (depth > 0);
    text = text.slice(open + 1, end - 1);
  }
  return text;
}

describe('touch targets', () => {
  for (const [file, path] of PLACES) {
    it(`${file}: ${path.join(' ')} is at least the control height`, () => {
      const css = readFileSync(`${process.cwd()}/src/${file}`, 'utf8');
      // Only the rule's own declarations, not those of a rule nested in it.
      const own = rule(css, path).replace(/[^{};]*\{[^{}]*\}/g, '');
      expect(own).toMatch(/min-height:\s*var\(--ft-control-height\)/);
    });
  }
});
