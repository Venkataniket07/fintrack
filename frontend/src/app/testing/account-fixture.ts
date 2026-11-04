import { Account } from '../models/account';

// An invented account for specs; override what the test is about.
export function account(over: Partial<Account> = {}): Account {
  return {
    id: 1,
    kind: 'savings',
    bank: 'HDFC',
    name: 'Test Savings',
    account_no_masked: 'XXXX0001',
    parent_account_id: null,
    snapshot: null,
    holder_name: null,
    holder_name_status: null,
    statements: null,
    ...over,
  };
}
