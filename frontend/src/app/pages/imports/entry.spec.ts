import { preview } from '../../testing/import-fixture';
import { autoChoice } from './entry';

// A file that is read and checked is imported by itself only when there is nothing left for the user to decide.
describe('autoChoice (a statement that can be imported without a decision)', () => {
  it('imports a matched account with a passing check, as the count the user would have seen', () => {
    expect(autoChoice(preview(), null)).toEqual({
      account_id: 1,
      accept_breaks: false,
      skip_deposit: false,
      expected_rows_new: 10,
    });
  });

  it('takes the account the user chose when the statement could go into several', () => {
    const p = preview({
      account: {
        status: 'choose',
        account_id: null,
        candidates: [
          { account_id: 1, name: 'Test Savings', account_no_masked: null, rows_duplicate: 2 },
          { account_id: 2, name: 'Test Current', account_no_masked: null, rows_duplicate: 5 },
        ],
        proposal: null,
      },
    });
    expect(autoChoice(p, 2)).toEqual({
      account_id: 2,
      accept_breaks: false,
      skip_deposit: false,
      expected_rows_new: 7,
    });
    expect(autoChoice(p, null)).toBeNull();
    expect(autoChoice(p, 9)).toBeNull();
  });

  it('does not take the chosen account over the one the statement matched', () => {
    expect(autoChoice(preview(), 2)).toEqual({
      account_id: 1,
      accept_breaks: false,
      skip_deposit: false,
      expected_rows_new: 10,
    });
  });

  it('is fine when the statement has no balance to check', () => {
    const p = preview({ balance: { status: 'not_run', breaks: [], footer: [], unreadable: [], problem_count: 0 } });
    expect(autoChoice(p, null)?.accept_breaks).toBe(false);
  });

  it.each([
    [
      'a failed balance check',
      { balance: { status: 'fail' as const, breaks: [], footer: [], unreadable: [], problem_count: 1 } },
    ],
    ['no bank', { bank: null }],
    ['a layout that does not match', { layout_changed: 'HDFC' }],
    [
      'a file that was imported before',
      { already_imported: { id: 3, account_id: 1, created_at: '2026-03-02T00:00:00Z' } },
    ],
    [
      'a new account to create',
      { account: { status: 'proposed' as const, account_id: null, candidates: [], proposal: null } },
    ],
    [
      'no account decided yet',
      { account: { status: 'needs_bank' as const, account_id: null, candidates: [], proposal: null } },
    ],
    [
      'a deposit balance to record',
      { deposit: { account_id: 4, proposal: null, balance_paise: 100, balance_date: '2026-03-31', ambiguous: false } },
    ],
    ['no new rows', { rows_new: 0, rows_duplicate: 12 }],
  ])('leaves it to the user with %s', (_, over) => {
    expect(autoChoice(preview(over), null)).toBeNull();
  });
});
