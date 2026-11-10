import { MissingRange, MonthAccountTotals, MonthTotals, ReportLine } from '../../models/report';
import { Period, parts, toIso } from '../../shared/period';
import { addDays, daysIn, rangeLabel } from '../../shared/range';

// What the Dashboard works out from the API's totals, on ISO text and integer paise, with no Date round trip.

const monthEnd = (y: number, m: number): string => {
  const t = new Date(Date.UTC(y, m, 0));
  return toIso(t.getUTCFullYear(), t.getUTCMonth() + 1, t.getUTCDate());
};

// The first of the month `k` months from a year and month (1 to 12); k may be negative.
const firstOfMonth = (y: number, m: number, k: number): string => {
  const t = new Date(Date.UTC(y, m - 1 + k, 1));
  return toIso(t.getUTCFullYear(), t.getUTCMonth() + 1, 1);
};

const monthsTouched = (from: string, to: string): number => {
  const [fy, fm] = parts(from);
  const [ty, tm] = parts(to);
  return (ty - fy) * 12 + tm - fm + 1;
};

// The period just before, for the change under each figure: a range of whole months moves by months (a month so
// far to the same days of the month before), any other range by its own length.
export function previousPeriod(from: string, to: string): Period {
  const [fy, fm, fd] = parts(from);
  if (fd === 1) {
    const n = monthsTouched(from, to);
    const start = firstOfMonth(fy, fm, -n);
    const [sy, sm] = parts(start);
    if (parts(addDays(to, 1))[2] === 1) return { from: start, to: monthEnd(sy, sm + n - 1) };
    const [ty, tm, td] = parts(to);
    const [py, pm] = parts(firstOfMonth(ty, tm, -n));
    const last = parts(monthEnd(py, pm))[2];
    return { from: start, to: toIso(py, pm, Math.min(td, last)) };
  }
  const len = daysIn(from, to);
  return { from: addDays(from, -len), to: addDays(from, -1) };
}

// How the earlier period reads in a sentence: "Sep", "1–4 Oct"; the year only when it is not the range's own.
export function previousLabel(from: string, to: string, today: string): string {
  const p = previousPeriod(from, to);
  const label = rangeLabel(p.from, p.to, today);
  const year = parts(to)[0];
  return parts(p.from)[0] === year && parts(p.to)[0] === year ? label.replace(` ${year}`, '') : label;
}

// "28.6%" of a total, from integer paise; a dash when there is no total.
export function share(amount: number, total: number): string {
  return total > 0 ? `${(Math.round((amount * 1000) / total) / 10).toFixed(1)}%` : '—';
}

export interface Delta {
  tone: 'none' | 'same' | 'good' | 'bad';
  paise: number;
  sign: '+' | '−' | '';
}

// The change from the earlier period. Colour says good or bad, not up or down: more income is good, more spend is not.
export function deltaOf(goodUp: boolean, now: number, before: number): Delta {
  if (now === 0 && before === 0) return { tone: 'none', paise: 0, sign: '' };
  const d = now - before;
  if (d === 0) return { tone: 'same', paise: 0, sign: '' };
  const good = goodUp ? d > 0 : d < 0;
  return { tone: good ? 'good' : 'bad', paise: Math.abs(d), sign: d > 0 ? '+' : '−' };
}

export interface SplitPart {
  name: 'Spends' | 'Invested' | 'Left over' | 'Over income';
  paise: number;
}

export interface Split {
  parts: SplitPart[];
  base: number; // what the shares are of: income, or what went out when that was more
  over: boolean;
}

// Where the income went. When spends and investments passed it, the third part is the excess and the shares are of
// what went out.
export function splitOf(income: number, spend: number, invested: number): Split | null {
  if (income <= 0) return null;
  const left = income - spend - invested;
  return {
    parts: [
      { name: 'Spends', paise: spend },
      { name: 'Invested', paise: invested },
      { name: left >= 0 ? 'Left over' : 'Over income', paise: Math.abs(left) },
    ],
    base: left >= 0 ? income : spend + invested,
    over: left < 0,
  };
}

export interface RingPart extends ReportLine {
  group?: boolean; // the parts after the fifth, as one
  members?: ReportLine[];
}

export const RING_PARTS = 5;

export interface WaitingSplit {
  lines: ReportLine[]; // the lines with the suggested transfers taken out
  waiting: { count: number; amount_paise: number };
}

// A suggested transfer is counted in its line until it is decided. The ring and the table show it as a part of its
// own, so it is taken out of the lines here and the two add up to what the lines did.
export function waitingSplit(lines: ReportLine[]): WaitingSplit {
  const waiting = { count: 0, amount_paise: 0 };
  const rest: ReportLine[] = [];
  for (const l of lines) {
    waiting.count += l.pending_count;
    waiting.amount_paise += l.pending_paise;
    const kept = { ...l, count: l.count - l.pending_count, amount_paise: l.amount_paise - l.pending_paise };
    if (kept.amount_paise > 0) rest.push(kept);
  }
  return { lines: rest, waiting };
}

// The largest `keep` by amount (five, or four to leave room for the part that waits), and the rest as one
// "Other (n)" part, so the ring stays readable.
export function ringParts(lines: ReportLine[], keep = RING_PARTS): RingPart[] {
  const sorted = lines.filter((l) => l.amount_paise > 0).sort((a, b) => b.amount_paise - a.amount_paise);
  const top: RingPart[] = sorted.slice(0, keep);
  const tail = sorted.slice(keep);
  if (tail.length > 0) {
    top.push({
      key: null,
      label: `Other (${tail.length})`,
      count: tail.reduce((s, l) => s + l.count, 0),
      amount_paise: tail.reduce((s, l) => s + l.amount_paise, 0),
      pending_count: 0,
      pending_paise: 0,
      group: true,
      members: tail,
    });
  }
  return top;
}

export const TREND_MONTHS = 6;

export interface TrendWindow {
  within: Period; // the range itself: its first and last months count only the days in it
  before: Period | null; // the whole months before it that fill the chart up to six; null when the range has six
}

// What the months chart asks for: the range, and when it touches fewer than six months, the whole months before.
export function trendWindow(from: string, to: string): TrendWindow {
  const k = monthsTouched(from, to);
  if (k >= TREND_MONTHS) return { within: { from, to }, before: null };
  const [fy, fm] = parts(from);
  const start = firstOfMonth(fy, fm, -(TREND_MONTHS - k));
  const [py, pm] = parts(firstOfMonth(fy, fm, -1));
  return { within: { from, to }, before: { from: start, to: monthEnd(py, pm) } };
}

export interface CoverageBars {
  covered: { left: number; width: number }[]; // percent of the range
  coveredDays: number;
  totalDays: number;
}

const pct = (days: number, total: number): number => Math.round((days * 10_000) / total) / 100;

// The days of the range an account has a statement for, as bars along it: the range less the missing days.
export function coverageBars(from: string, to: string, missing: MissingRange[]): CoverageBars {
  const totalDays = daysIn(from, to);
  const gaps = missing
    .map((m) => ({ from: m.date_from < from ? from : m.date_from, to: m.date_to > to ? to : m.date_to }))
    .filter((g) => g.from <= g.to)
    .sort((a, b) => (a.from < b.from ? -1 : 1));
  const covered: CoverageBars['covered'] = [];
  let coveredDays = 0;
  const add = (start: string, end: string) => {
    covered.push({ left: pct(daysIn(from, start) - 1, totalDays), width: pct(daysIn(start, end), totalDays) });
    coveredDays += daysIn(start, end);
  };
  let cursor = from;
  for (const g of gaps) {
    if (g.from > cursor) add(cursor, addDays(g.from, -1));
    if (addDays(g.to, 1) > cursor) cursor = addDays(g.to, 1);
  }
  if (cursor <= to) add(cursor, to);
  return { covered, coveredDays, totalDays };
}

const MONTH_NAMES = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export interface TrendMonth {
  y: number;
  m: number;
  label: string;
  inRange: boolean;
  part: { from: number; to: number } | null; // the days of the month it holds, when not all of them
  from: string; // the days it holds, as ISO dates: what its transactions are
  to: string;
  spend: number;
  income: number;
  invested: number;
  accounts: MonthAccountTotals[];
}

// The months chart's bars: the months before (whole, outside the range, none of them empty before the first with
// anything in it) and then the months of the range, a first or last month holding only its days in the range.
export function trendMonths(series: { before: MonthTotals[]; within: MonthTotals[] }): TrendMonth[] {
  const row = (t: MonthTotals, inRange: boolean): TrendMonth => {
    const [y, m] = parts(`${t.month}-01`);
    const [, , fd] = parts(t.date_from);
    const [, , td] = parts(t.date_to);
    const whole = fd === 1 && td === parts(monthEnd(y, m))[2];
    return {
      y,
      m,
      label: MONTH_NAMES[m - 1],
      inRange,
      part: whole ? null : { from: fd, to: td },
      from: t.date_from,
      to: t.date_to,
      spend: t.spend_paise,
      income: t.income_paise,
      invested: t.invested_paise,
      accounts: t.accounts,
    };
  };
  const filled = (t: MonthTotals) => t.spend_count + t.income_count + t.invested_count > 0;
  const first = series.before.findIndex(filled);
  const before = first < 0 ? [] : series.before.slice(first);
  return [...before.map((t) => row(t, false)), ...series.within.map((t) => row(t, true))];
}
