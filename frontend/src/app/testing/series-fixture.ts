import { Series } from '../models/recurring';

export function series(over: Partial<Series> = {}): Series {
  return {
    id: 1,
    account_id: 1,
    account_name: 'Test Account One',
    party_id: 1,
    party_name: 'Test Lender One',
    direction: 'debit',
    cadence: 'monthly',
    due_day: 5,
    expected_amount_paise: 1250000,
    status: 'suggested',
    occurrences: 6,
    first_date: '2025-11-05',
    last_date: '2026-04-05',
    next_due: '2026-05-05',
    missed: 0,
    expected: [],
    drift_paise: null,
    drift_date: null,
    ...over,
  };
}
