import { CommitResult, Preview } from '../models/import';

// An invented passing preview, matched to account 1; override what the test is about.
export function preview(over: Partial<Preview> = {}): Preview {
  return {
    token: 'tok-1',
    file_name: 'test-statement.xlsx',
    file_type: 'xlsx',
    file_size: 2048,
    file_hash: 'hash-1',
    bank: 'HDFC',
    bank_source: 'detected',
    bank_confidence: 90,
    known_banks: ['HDFC', 'Indian Bank', 'SBI'],
    holder_name: null,
    account_no_masked: 'XXXX0001',
    period_from: '2026-03-01',
    period_to: '2026-03-31',
    rows: 12,
    totals: {
      debit_paise: 1_000_000,
      credit_paise: 2_500_000,
      debit_count: 8,
      credit_count: 4,
      opening_paise: 5_000_000,
      closing_paise: 6_500_000,
    },
    footer: {},
    balance: { status: 'pass', breaks: [], footer: [], unreadable: [], problem_count: 0 },
    account: { status: 'matched', account_id: 1, candidates: [], proposal: null },
    deposit: null,
    rows_new: 10,
    rows_duplicate: 2,
    already_imported: null,
    layout_changed: null,
    ...over,
  };
}

export function commitResult(over: Partial<CommitResult> = {}): CommitResult {
  return {
    import_id: 1,
    account_id: 1,
    account_created: false,
    deposit_account_id: null,
    deposit_created: false,
    rows: 12,
    rows_new: 10,
    rows_duplicate: 2,
    counts_changed: false,
    balance_check: 'pass',
    breaks_accepted: false,
    file_stored: true,
    holder_name_suggested: false,
    account_number_saved: false,
    hooks_done: true,
    ...over,
  };
}
