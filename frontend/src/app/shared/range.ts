import { Period, PeriodProblem, parts, problemOf, toIso } from './period';

// The date-range control's rules, on ISO text. Day arithmetic goes through UTC only to count days; the text
// that comes back is never read from a local time, so no time zone can move a day.

export interface QuickRange extends Period {
  id: string;
  label: string;
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export function addDays(iso: string, n: number): string {
  const [y, m, d] = parts(iso);
  const t = new Date(Date.UTC(y, m - 1, d + n));
  return toIso(t.getUTCFullYear(), t.getUTCMonth() + 1, t.getUTCDate());
}

// Both ends counted.
export function daysIn(from: string, to: string): number {
  const [fy, fm, fd] = parts(from);
  const [ty, tm, td] = parts(to);
  return Math.round((Date.UTC(ty, tm - 1, td) - Date.UTC(fy, fm - 1, fd)) / 86_400_000) + 1;
}

function monthEnd(y: number, m: number): string {
  const t = new Date(Date.UTC(y, m, 0));
  return toIso(t.getUTCFullYear(), t.getUTCMonth() + 1, t.getUTCDate());
}

// The first of the month k months from this year and month (1 to 12).
function firstOfMonth(y: number, m: number, k: number): string {
  const t = new Date(Date.UTC(y, m - 1 + k, 1));
  return toIso(t.getUTCFullYear(), t.getUTCMonth() + 1, 1);
}

export function quickRanges(today: string): QuickRange[] {
  const [y, m] = parts(today);
  const quarterEnd = monthEnd(y, Math.floor((m - 1) / 3) * 3);
  const [qy, qm] = parts(quarterEnd);
  return [
    { id: 'this-month', label: 'This month', from: firstOfMonth(y, m, 0), to: today },
    { id: 'last-month', label: 'Last month', from: firstOfMonth(y, m, -1), to: monthEnd(y, m - 1) },
    { id: 'last-3', label: 'Last 3 months', from: firstOfMonth(y, m, -2), to: today },
    { id: 'last-quarter', label: 'Last quarter', from: firstOfMonth(qy, qm, -2), to: quarterEnd },
    {
      id: 'financial-year',
      label: 'This financial year',
      from: firstOfMonth(m >= 4 ? y : y - 1, 4, 0),
      to: today,
    },
    { id: 'this-year', label: 'This year', from: toIso(y, 1, 1), to: today },
    { id: 'last-12', label: 'Last 12 months', from: addDays(today, -364), to: today },
  ];
}

// What is wrong with the two dates, or null when they can be used.
export function rangeProblem(from: string, to: string, today: string): PeriodProblem | null {
  const basic = problemOf(from, to);
  if (basic === 'incomplete' || basic === 'reversed') return basic;
  if (to > today) return 'future';
  return basic;
}

const isMonthStart = (iso: string) => parts(iso)[2] === 1;
const isMonthEnd = (iso: string, today: string) => addDays(iso, 1).endsWith('-01') || iso === today;
const monthCount = (from: string, to: string) => {
  const [fy, fm] = parts(from);
  const [ty, tm] = parts(to);
  return (ty - fy) * 12 + tm - fm + 1;
};
const dayMonth = (iso: string) => `${parts(iso)[2]} ${MONTHS[parts(iso)[1] - 1]}`;
const dayMonthYear = (iso: string) => `${dayMonth(iso)} ${parts(iso)[0]}`;

// "Sep 2026", "1–27 Oct 2026", "Jul – Sep 2026"; days with the year only when it differs.
export function rangeLabel(from: string, to: string, today: string): string {
  const [fy, fm] = parts(from);
  const [ty, tm, td] = parts(to);
  const sameYear = fy === ty;
  const wholeMonths = isMonthStart(from) && addDays(to, 1).endsWith('-01');
  if (isMonthStart(from) && isMonthEnd(to, today) && fm === tm && sameYear) {
    return wholeMonths ? `${MONTHS[fm - 1]} ${fy}` : `1–${td} ${MONTHS[tm - 1]} ${ty}`;
  }
  if (wholeMonths) {
    return sameYear
      ? `${MONTHS[fm - 1]} – ${MONTHS[tm - 1]} ${ty}`
      : `${MONTHS[fm - 1]} ${fy} – ${MONTHS[tm - 1]} ${ty}`;
  }
  if (sameYear && fm === tm) return `${parts(from)[2]}–${td} ${MONTHS[tm - 1]} ${ty}`;
  return sameYear
    ? `${dayMonth(from)} – ${dayMonthYear(to)}`
    : `${dayMonthYear(from)} – ${dayMonthYear(to)}`;
}

// The range just before or after this one, or null when there is none: nothing starts after today or ends
// before the first statement. Whole months move by months; any other range moves by its own length.
export function stepRange(
  from: string,
  to: string,
  today: string,
  first: string | null,
  dir: -1 | 1,
): Period | null {
  let next: Period;
  if (isMonthStart(from) && isMonthEnd(to, today)) {
    const n = monthCount(from, to);
    const [y, m] = parts(from);
    const start = firstOfMonth(y, m, dir * n);
    const [sy, sm] = parts(start);
    const end = monthEnd(sy, sm + n - 1);
    next = { from: start, to: end > today ? today : end };
  } else {
    const len = daysIn(from, to);
    const start = addDays(from, dir * len);
    const end = addDays(to, dir * len);
    next = { from: start, to: end > today ? today : end };
  }
  if (next.from > today) return null;
  if (first !== null && next.to < first) return null;
  return next;
}

// Six weeks of ISO days, Sunday first, that cover the month (month is 1 to 12).
export function monthGrid(year: number, month: number): string[][] {
  const first = toIso(year, month, 1);
  const weekday = new Date(Date.UTC(year, month - 1, 1)).getUTCDay();
  const start = addDays(first, -weekday);
  return Array.from({ length: 6 }, (_, w) =>
    Array.from({ length: 7 }, (_, d) => addDays(start, w * 7 + d)),
  );
}
