// The API says two names are close (level 2) but not why. The reason is one of three rules, each exact, so it can be
// told again from the two names. These follow backend/app/names.py; a name that fits none of them gives null and the
// caller keeps its general sentence.
const TITLES = new Set(['mr', 'mrs', 'ms', 'miss', 'smt', 'shri', 'sri', 'shree', 'dr', 'prof']);
const MIN_TYPO_LETTERS = 6;

function words(name: string): string[] {
  const parts = name
    .toLowerCase()
    .split(/[^\p{L}\p{N}]+/u)
    .filter(Boolean);
  while (parts.length && TITLES.has(parts[0])) parts.shift();
  while (parts.length && TITLES.has(parts[parts.length - 1])) parts.pop();
  return parts;
}

const standsFor = (a: string, b: string) =>
  a === b || (a.length === 1 && b.startsWith(a)) || (b.length === 1 && a.startsWith(b));

function initialsFit(a: string[], b: string[]): boolean {
  if (a.length !== b.length || !a.some((w) => w.length > 1 && b.includes(w))) return false;
  const assign = (i: number, free: string[]): boolean =>
    i === a.length ||
    free.some(
      (w, j) => standsFor(a[i], w) && assign(i + 1, [...free.slice(0, j), ...free.slice(j + 1)]),
    );
  return assign(0, b);
}

function oneTypo(a: string, b: string): boolean {
  const letters = (s: string) => s.replace(/ /g, '').length;
  if (Math.min(letters(a), letters(b)) < MIN_TYPO_LETTERS || Math.abs(a.length - b.length) > 1)
    return false;
  let i = 0;
  while (i < Math.min(a.length, b.length) && a[i] === b[i]) i++;
  const ra = a.slice(i);
  const rb = b.slice(i);
  if (a.length === b.length) {
    return (
      ra.slice(1) === rb.slice(1) ||
      (ra.slice(0, 2) === [...rb.slice(0, 2)].reverse().join('') && ra.slice(2) === rb.slice(2))
    );
  }
  const [longer, shorter] = a.length > b.length ? [ra, rb] : [rb, ra];
  return longer.slice(1) === shorter;
}

// A phrase that completes "The names are close: …", or null.
export function closeness(a: string, b: string): string | null {
  const wa = words(a);
  const wb = words(b);
  if ([...wa].sort().join(' ') === [...wb].sort().join(' ') && wa.length > 0)
    return 'the same words in another order.';
  if (initialsFit(wa, wb)) return 'one name has an initial where the other has the whole word.';
  if (oneTypo(wa.join(' '), wb.join(' '))) return 'the names differ by one letter.';
  return null;
}
