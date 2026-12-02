import { MissingRange, ReportSummary } from '../../models/report';
import { parts } from '../../shared/period';

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

// "10 Oct", "20–26 Oct", "28 Sep – 3 Oct"; the year only when it is not the range's own (`year`).
export function shortRange(m: MissingRange, year: number): string {
  const [fy, fm, fd] = parts(m.date_from);
  const [ty, tm, td] = parts(m.date_to);
  const y = (n: number) => (n === year ? '' : ` ${n}`);
  if (m.date_from === m.date_to) return `${fd} ${MONTHS[fm - 1]}${y(fy)}`;
  if (fy === ty && fm === tm) return `${fd}–${td} ${MONTHS[tm - 1]}${y(ty)}`;
  return `${fd} ${MONTHS[fm - 1]}${y(fy)} – ${td} ${MONTHS[tm - 1]}${y(ty)}`;
}

// How many gaps one account names before "and n more".
const NAMED = 2;

// Each account that lacks statements for part of the range, with the days: "HDFC Savings 20–26 Oct and 1 more". The
// hero, Needs you and the statements card all say it from this, so they cannot disagree.
export function gapNames(s: ReportSummary): string[] {
  const year = parts(s.date_to)[0];
  return s.coverage
    .filter((a) => a.missing.length > 0)
    .map((a) => {
      const shown = a.missing.slice(0, NAMED).map((m) => shortRange(m, year));
      const rest = a.missing.length - NAMED;
      return `${a.account_name} ${shown.join(', ')}${rest > 0 ? ` and ${rest} more` : ''}`;
    });
}
