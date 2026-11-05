import { OccurrenceState, Series } from '../../models/recurring';

const MONTHS = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
];

export interface MonthItem {
  seriesId: number;
  name: string;
  direction: 'debit' | 'credit';
  invest: boolean; // most of its rows are in an investment category
  date: string;
  state: OccurrenceState;
  amount_paise: number;
  account: string;
}

export interface Tally {
  count: number;
  paise: number;
}

export interface MonthFigures {
  out: Tally; // everything that goes out this month, in any state
  byState: Record<OccurrenceState, Tally>;
  incomeLeftOut: boolean; // money in is shown in the list but not added up
}

const STATES: readonly OccurrenceState[] = ['paid', 'due', 'missed', 'no_statement', 'upcoming'];

// "October" from "2026-10-27", read from the text so no time zone can move it.
export function monthName(iso: string): string {
  return MONTHS[Number(iso.slice(5, 7)) - 1];
}

// The confirmed series' dates that fall in today's month, with the state the API gave each. A suggestion is not yet
// a recurring payment, so it is not here.
export function monthItems(list: Series[], today: string): MonthItem[] {
  const month = today.slice(0, 7);
  const items: MonthItem[] = [];
  for (const s of list) {
    if (s.status !== 'confirmed') continue;
    for (const o of s.expected) {
      if (!o.date.startsWith(month)) continue;
      items.push({
        seriesId: s.id,
        name: s.party_name,
        direction: s.direction,
        invest: s.invest,
        date: o.date,
        state: o.state,
        amount_paise: s.expected_amount_paise,
        account: s.account_name,
      });
    }
  }
  return items.sort((a, b) => a.date.localeCompare(b.date) || a.name.localeCompare(b.name) || a.seriesId - b.seriesId);
}

export function monthFigures(items: MonthItem[]): MonthFigures {
  const byState = Object.fromEntries(STATES.map((s) => [s, { count: 0, paise: 0 }])) as Record<OccurrenceState, Tally>;
  const out: Tally = { count: 0, paise: 0 };
  let incomeLeftOut = false;
  for (const i of items) {
    if (i.direction === 'credit') {
      incomeLeftOut = true;
      continue;
    }
    out.count += 1;
    out.paise += i.amount_paise;
    byState[i.state].count += 1;
    byState[i.state].paise += i.amount_paise;
  }
  return { out, byState, incomeLeftOut };
}
