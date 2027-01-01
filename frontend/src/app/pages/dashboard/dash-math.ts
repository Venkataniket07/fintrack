import { MissingRange, MonthAccountTotals, MonthTotals, ReportLine, ReportSummary } from '../../models/report';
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

// "28.6%" of a total, from integer paise; a dash when there is no total. A share too small for one decimal reads
// "<0.1%", so only an amount of zero reads "0.0%".
export function share(amount: number, total: number): string {
  if (total <= 0) return '—';
  const tenths = Math.round((amount * 1000) / total);
  return amount > 0 && tenths === 0 ? '<0.1%' : `${(tenths / 10).toFixed(1)}%`;
}

export interface Delta {
  tone: 'none' | 'same' | 'good' | 'bad' | 'neutral';
  paise: number;
  sign: '+' | '−' | '';
}

// The change from the earlier period. Colour says good or bad, not up or down: more income is good, more spend is not.
// `goodUp` null is a figure with no good direction (what was invested: more is not better unless there is a target).
export function deltaOf(goodUp: boolean | null, now: number, before: number): Delta {
  if (now === 0 && before === 0) return { tone: 'none', paise: 0, sign: '' };
  const d = now - before;
  if (d === 0) return { tone: 'same', paise: 0, sign: '' };
  const good = goodUp === null ? null : goodUp ? d > 0 : d < 0;
  return { tone: good === null ? 'neutral' : good ? 'good' : 'bad', paise: Math.abs(d), sign: d > 0 ? '+' : '−' };
}

export interface SplitPart {
  name: 'Spends' | 'Invested' | 'Left over';
  paise: number;
}

export interface Split {
  parts: SplitPart[]; // Spends, Invested and, when there is any, what was left over
  income: number; // the base of every share; 0 when there was none
  out: number; // spends and invested together
  over: number; // what went out beyond income; 0 when it did not
}

// Signed paise left over after spends and investments (negative when outgoings exceed income).
export function leftOf(s: ReportSummary): number {
  return s.income.total_paise - s.expense.total_paise - s.investment.invested.total_paise;
}

// Where the income went. Every share is of income, so each period reads against the same base; when spends and
// investments passed it, the excess is not a part of its own: it is `over`, the portion beyond the 100% income line.
// With no income only the amounts are known (shares read "—") and what went out is the whole deficit.
export function splitOf(income: number, spend: number, invested: number): Split | null {
  const out = spend + invested;
  if (income <= 0 && out <= 0) return null;
  const base = Math.max(0, income);
  const parts: SplitPart[] = [
    { name: 'Spends', paise: spend },
    { name: 'Invested', paise: invested },
  ];
  const left = base - out;
  if (left > 0) parts.push({ name: 'Left over', paise: left });
  return { parts, income: base, out, over: Math.max(0, -left) };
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

export type Cover = 'full' | 'partial' | 'none';

export interface PeriodCover {
  state: Cover;
  days: number;
  missingDays: number; // days at least one account has no statement for
}

// What the statements cover of a summary's range, from the same per-account missing dates the coverage card draws.
// `none`: no account has a statement for any day, or there is no account to have one; the zeros are then no data.
export function coverOf(s: ReportSummary): PeriodCover {
  const days = daysIn(s.date_from, s.date_to);
  let any = false;
  const gaps: { from: string; to: string }[] = [];
  for (const a of s.coverage) {
    const mine = a.missing
      .map((m) => ({ from: m.date_from < s.date_from ? s.date_from : m.date_from, to: m.date_to > s.date_to ? s.date_to : m.date_to }))
      .filter((g) => g.from <= g.to);
    if (mine.reduce((t, g) => t + daysIn(g.from, g.to), 0) < days) any = true;
    gaps.push(...mine);
  }
  gaps.sort((a, b) => (a.from < b.from ? -1 : 1));
  let missingDays = 0;
  let cursor = '';
  for (const g of gaps) {
    const start = g.from > cursor ? g.from : addDays(cursor, 1);
    if (g.to >= start) missingDays += daysIn(start, g.to);
    if (g.to > cursor) cursor = g.to;
  }
  return { days, missingDays, state: !any ? 'none' : missingDays === 0 ? 'full' : 'partial' };
}

// Whether a change against the period before can be read as better or worse. It cannot when either period lacks
// statements (a lower spend may only be a missing statement) or the two are not the same number of days. Whole calendar
// months are the exception: October against November is a month against a month, whatever their lengths.
export interface Comparison {
  kind: 'clean' | 'qualified' | 'unavailable';
  note: string; // why it is qualified or unavailable, in words for the page
}

const wholeMonths = (from: string, to: string): boolean => parts(from)[2] === 1 && parts(addDays(to, 1))[2] === 1;

export function compare(now: ReportSummary, before: ReportSummary | null, label: string): Comparison | null {
  if (!before) return null;
  const a = coverOf(now);
  const b = coverOf(before);
  if (b.state === 'none') return { kind: 'unavailable', note: `No statements cover ${label}, so there is nothing to compare with` };
  if (a.state === 'none') return { kind: 'unavailable', note: 'No statements cover this period, so there is nothing to compare' };
  const why: string[] = [];
  if (a.state === 'partial') why.push('statements are missing for part of this period');
  if (b.state === 'partial') why.push(`statements are missing for part of ${label}`);
  const monthForMonth =
    wholeMonths(now.date_from, now.date_to) &&
    wholeMonths(before.date_from, before.date_to) &&
    monthsTouched(now.date_from, now.date_to) === monthsTouched(before.date_from, before.date_to);
  if (a.days !== b.days && !monthForMonth) why.push(`${a.days} days against ${b.days}`);
  if (!why.length) return { kind: 'clean', note: '' };
  const text = why.join('; ');
  return { kind: 'qualified', note: `Not like for like: ${text}` };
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
  coverage: Cover; // none: no statement covers the month, so its figures are missing, not zero
  days: number;
  coveredDays: number;
}

// The months chart's bars: the months before (whole, outside the range, none of them empty before the first with
// anything in it or a statement) and then the months of the range, a first or last month holding only its days in the range.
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
      coverage: t.coverage,
      days: t.days,
      coveredDays: t.covered_days,
    };
  };
  const filled = (t: MonthTotals) => t.spend_count + t.income_count + t.invested_count > 0 || t.coverage !== 'none';
  const first = series.before.findIndex(filled);
  const before = first < 0 ? [] : series.before.slice(first);
  return [...before.map((t) => row(t, false)), ...series.within.map((t) => row(t, true))];
}
