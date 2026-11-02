// A period as ISO text ("2026-10-26"). Dates are never turned into a Date and back through UTC, so
// no time zone can move a day. The one-year rule mirrors the API: the end must be before the start's date one
// year later (1 Nov 2025 to 31 Oct 2026 is allowed, to 1 Nov 2026 is not).

export interface Period {
  from: string;
  to: string;
}

export type PeriodProblem = 'incomplete' | 'reversed' | 'too_long' | 'future';

export const PROBLEM_TEXT: Record<PeriodProblem, string> = {
  incomplete: 'Choose both dates.',
  reversed: 'The start date is after the end date.',
  too_long: 'Choose up to one year.',
  future: 'Choose a day up to today.',
};

const ISO = /^(\d{4})-(\d{2})-(\d{2})$/;
const pad = (n: number, width = 2) => String(n).padStart(width, '0');

export function toIso(y: number, m: number, d: number): string {
  return `${pad(y, 4)}-${pad(m)}-${pad(d)}`;
}

// Today in this computer's own calendar.
export function todayIso(): string {
  const n = new Date();
  return toIso(n.getFullYear(), n.getMonth() + 1, n.getDate());
}

export function parts(iso: string): [number, number, number] {
  const m = ISO.exec(iso);
  if (!m) throw new Error(`not an ISO date: ${iso}`);
  return [Number(m[1]), Number(m[2]), Number(m[3])];
}

export function thisMonth(today: string): Period {
  const [y, m] = parts(today);
  return { from: toIso(y, m, 1), to: today };
}

export function lastMonth(today: string): Period {
  const [y, m] = parts(today);
  const py = m === 1 ? y - 1 : y;
  const pm = m === 1 ? 12 : m - 1;
  return { from: toIso(py, pm, 1), to: toIso(py, pm, new Date(y, m - 1, 0).getDate()) };
}

// The same date next year; 29 February becomes 28 February.
export function oneYearLater(iso: string): string {
  const [y, m, d] = parts(iso);
  return toIso(y + 1, m, m === 2 && d === 29 ? 28 : d);
}

// What is wrong with the two dates, or null when they can be sent. A blank or half-typed date is incomplete.
export function problemOf(from: string, to: string): PeriodProblem | null {
  if (!ISO.test(from) || !ISO.test(to)) return 'incomplete';
  if (from > to) return 'reversed';
  if (to >= oneYearLater(from)) return 'too_long';
  return null;
}
