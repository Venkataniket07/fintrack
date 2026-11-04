import { MissedPage, MissedPair, OwnUpiId, TransferLink, TransferPage, TransferSide } from '../models/transfer';
import { txn } from './transaction-fixture';

export function side(over: Partial<TransferSide> = {}): TransferSide {
  return { account_id: 1, account_name: 'Test Savings', bank: 'hdfc', last4: '0001', transaction: txn(), ...over };
}

// An invented two-sided suggestion: a debit in one account, the same amount credited in another.
export function link(over: Partial<TransferLink> = {}): TransferLink {
  return {
    id: 1,
    status: 'suggested',
    source: 'matcher',
    score: 80,
    amount_paise: 250_000,
    debit: side({
      transaction: txn({ id: 10, direction: 'debit', amount_paise: 250_000, txn_date: '2026-03-10', narration: 'IMPS-TEST DEBIT NARRATION' }),
    }),
    credit: side({
      account_id: 2,
      account_name: 'Test Current',
      bank: 'indian_bank',
      last4: '5530',
      transaction: txn({ id: 11, account_id: 2, direction: 'credit', amount_paise: 250_000, txn_date: '2026-03-11', narration: 'IMPS-TEST CREDIT NARRATION' }),
    }),
    reasons: [
      { code: 'amount', text: 'Same amount.', points: 40 },
      { code: 'date', text: '1 day apart.', points: 20 },
      { code: 'own_name', text: 'Debit narration names one of your own names.', points: 20 },
    ],
    created_at: '2026-03-12T00:00:00+00:00',
    decided_at: null,
    ...over,
  };
}

// A sweep into an own deposit: the credit leg has no statement row.
export function sweepLink(over: Partial<TransferLink> = {}): TransferLink {
  return link({
    id: 2,
    score: 90,
    amount_paise: 15_500_000,
    debit: side({ transaction: txn({ id: 20, direction: 'debit', amount_paise: 15_500_000, narration: 'SWEEP TFR DR TEST' }) }),
    credit: { account_id: 3, account_name: 'Test SBI MOD', bank: null, last4: null, transaction: null },
    reasons: [{ code: 'sweep', text: 'SBI auto sweep: this debit moves money to your own term deposit.', points: 0 }],
    ...over,
  });
}

// An ATM withdrawal moved to the own cash account: the credit leg has no statement row.
export function cashOutLink(over: Partial<TransferLink> = {}): TransferLink {
  return link({
    id: 4,
    score: 70,
    amount_paise: 500_000,
    debit: side({ transaction: txn({ id: 30, direction: 'debit', amount_paise: 500_000, txn_date: '2026-03-10', narration: 'ATM WDL TEST BRANCH' }) }),
    credit: { account_id: 4, account_name: 'Test Cash', bank: null, last4: null, transaction: null },
    reasons: [{ code: 'cash', text: 'ATM withdrawal: this debit may be cash moved to your cash account.', points: 0 }],
    ...over,
  });
}

// A cash deposit moved in from the own cash account: the debit leg has no statement row.
export function cashInLink(over: Partial<TransferLink> = {}): TransferLink {
  return link({
    id: 5,
    score: 70,
    amount_paise: 750_000,
    debit: { account_id: 4, account_name: 'Test Cash', bank: null, last4: null, transaction: null },
    credit: side({ transaction: txn({ id: 31, direction: 'credit', amount_paise: 750_000, txn_date: '2026-03-11', narration: 'CSH DEP (CDM) TEST BRANCH' }) }),
    reasons: [{ code: 'cash', text: 'Cash deposit: this credit may be cash moved in from your cash account.', points: 0 }],
    ...over,
  });
}

export function transferPage(items: TransferLink[], over: Partial<TransferPage> = {}): TransferPage {
  const counts = { suggested: 0, confirmed: 0, rejected: 0 };
  for (const i of items) counts[i.status] += 1;
  return { items, total: items.length, counts, limit: 50, offset: 0, last_checked: null, ...over };
}

// An invented pair that fits every matching rule but shows no sign of being the user's own money.
export function missedPair(over: Partial<MissedPair> = {}): MissedPair {
  return {
    days_apart: 2,
    debit: side({
      transaction: txn({ id: 40, direction: 'debit', amount_paise: 1_200_000, txn_date: '2026-09-08', narration: 'IMPS-TEST OUT NARRATION' }),
    }),
    credit: side({
      account_id: 2,
      account_name: 'Test Current',
      bank: 'indian_bank',
      last4: '5530',
      transaction: txn({ id: 41, account_id: 2, direction: 'credit', amount_paise: 1_200_000, txn_date: '2026-09-10', narration: 'IMPS-TEST IN NARRATION' }),
    }),
    ...over,
  };
}

export function missedPage(items: MissedPair[], over: Partial<MissedPage> = {}): MissedPage {
  return { items, answered: 0, size: 50, ...over };
}

// An invented UPI ID seen on two confirmed transfers.
export function ownUpiId(over: Partial<OwnUpiId> = {}): OwnUpiId {
  return { alias_id: 21, vpa: 'test.user@testbank', payee_id: 7, payee_name: 'Test User', transfers: 2, last_date: '2026-03-12', ...over };
}
