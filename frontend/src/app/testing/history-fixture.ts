import { AccountCoverage, HistoryItem, UndoPreview, UndoResult } from '../models/history';

// An invented active import with its original file stored; override what the test is about.
export function item(over: Partial<HistoryItem> = {}): HistoryItem {
  return {
    id: 1,
    account_id: 1,
    account_name: 'Test Savings',
    bank: 'HDFC',
    file_name: 'test-statement.xlsx',
    file_type: 'xlsx',
    file_size: 2048,
    period_from: '2026-03-01',
    period_to: '2026-03-31',
    rows_new: 10,
    rows_duplicate: 2,
    balance_check: 'pass',
    balance_breaks: 0,
    breaks_accepted: false,
    status: 'active',
    created_at: '2026-10-20T08:15:00Z',
    undone_at: null,
    file_stored: true,
    file_deleted_at: null,
    ...over,
  };
}

export function coverage(over: Partial<AccountCoverage> = {}): AccountCoverage {
  return {
    account_id: 1,
    account_name: 'Test Savings',
    bank: 'HDFC',
    imports: 1,
    ranges: [{ period_from: '2026-03-01', period_to: '2026-03-31' }],
    gaps: [],
    jumps: [],
    ...over,
  };
}

export function undoResult(over: Partial<UndoResult> = {}): UndoResult {
  return {
    import_id: 1,
    rows_removed: 10,
    rows_kept: 0,
    snapshots_removed: 1,
    confirmed_links_removed: 0,
    other_links_removed: 0,
    ...over,
  };
}

export function undoPreview(over: Partial<UndoPreview> = {}): UndoPreview {
  return {
    import_id: 4,
    manual_category_rows: 0,
    note_rows: 0,
    manual_person_rows: 0,
    rows_edited: 0,
    rejected_pairs: 0,
    ...over,
  };
}
