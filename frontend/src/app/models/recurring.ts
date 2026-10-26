// Mirrors GET /api/recurring one-to-one.
export type SeriesStatus = 'suggested' | 'confirmed' | 'dismissed';
export type Cadence = 'weekly' | 'monthly' | 'quarterly' | 'half_yearly' | 'yearly';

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
  missed: number; // payments due since the last one that did not come
  drift_paise: number | null; // a newer payment at another amount, minus the expected one
  drift_date: string | null;
}

export interface SeriesList {
  items: Series[];
}
