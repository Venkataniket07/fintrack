import { TransferLink, TransferPage, TransferSide } from '../models/transfer';
import { txn } from './transaction-fixture';

export function side(over: Partial<TransferSide> = {}): TransferSide {
  return { account_id: 1, account_name: 'Test Savings', transaction: txn(), ...over };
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
      transaction: txn({ id: 11, account_id: 2, direction: 'credit', amount_paise: 250_000, txn_date: '2026-03-11', narration: 'IMPS-TEST CREDIT NARRATION' }),
    }),
    reasons: [
      { code: 'amount', text: 'Same amount.', points: 30 },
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
    credit: { account_id: 3, account_name: 'Test SBI MOD', transaction: null },
    reasons: [{ code: 'sweep', text: 'SBI auto sweep: this debit moves money to your own term deposit.', points: 0 }],
    ...over,
  });
}

export function transferPage(items: TransferLink[], over: Partial<TransferPage> = {}): TransferPage {
  const counts = { suggested: 0, confirmed: 0, rejected: 0 };
  for (const i of items) counts[i.status] += 1;
  return { items, total: items.length, counts, limit: 50, offset: 0, ...over };
}
