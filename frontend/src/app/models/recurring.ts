// Mirrors GET /api/recurring one-to-one.
export type SeriesStatus = 'suggested' | 'confirmed' | 'dismissed';
export type Cadence = 'weekly' | 'monthly' | 'quarterly' | 'half_yearly' | 'yearly';

export type OccurrenceState = 'paid' | 'due' | 'missed' | 'no_statement' | 'upcoming';

// The last payment (paid), then each expected one; empty for a dismissed series.
export interface Occurrence {
  date: string;
  state: OccurrenceState;
}

export interface Series {
  id: number;
  account_id: number;
  account_name: string;
  party_id: number;
  party_name: string;
  direction: 'debit' | 'credit';
  cadence: Cadence;
  due_day: number | null; // fixed-day debits; 29 to 31 mean the month's last day when it is shorter
  expected_amount_paise: number;
  status: SeriesStatus;
  occurrences: number;
  first_date: string | null; // null when an undo removed every row
  last_date: string | null;
  next_due: string | null; // the first expected date not yet missed; null for a dismissed series
  missed: number; // payments due since the last one that did not come, whether or not a statement covers the date
  drift_paise: number | null; // a newer payment at another amount, minus the expected one
  drift_date: string | null;
  expected: Occurrence[];
  score: number | null; // 0 to 100: how much it looks like a real recurring payment; null for a dismissed series
  reasons: { points: number; text: string }[]; // what the score adds up from
  invest: boolean; // most of its rows are in an investment category (a SIP)
}

// The answer to looking for repeats again: what changed among the suggestions.
export interface Found {
  added: number;
  kept: number;
  removed: number;
}

export interface SeriesList {
  items: Series[];
  total: number; // how many there are in all; the list holds at most 500
}
