import { Category } from '../models/category';
import { SimilarRows, Transaction, TransactionPage } from '../models/transaction';

// An invented debit row; override what the test is about.
export function txn(over: Partial<Transaction> = {}): Transaction {
  return {
    id: 1,
    account_id: 1,
    txn_date: '2026-03-05',
    direction: 'debit',
    amount_paise: 12_345,
    balance_paise: 90_000,
    narration: 'UPI-TEST SHOP TWO-TESTSHOP@YBL-YESB0YBLUPI-428157026989-ORDER',
    ref_no: null,
    channel: 'UPI',
    flags: [],
    category_key: null,
    category_source: 'none',
    transfer_link_id: null,
    transfer_status: null,
    ...over,
  };
}

export function page(items: Transaction[], over: Partial<TransactionPage> = {}): TransactionPage {
  return { items, total: items.length, limit: 50, offset: 0, ...over };
}

export function category(over: Partial<Category> = {}): Category {
  return {
    key: 'food',
    label: 'Food & Dining',
    kind: 'expense',
    keywords: [],
    channels: [],
    exclude_from_spend: false,
    ...over,
  };
}

export function similarRows(items: Transaction[], over: Partial<SimilarRows> = {}): SimilarRows {
  return { basis: 'vpa', match: 'testshop@ybl', count: items.length, items, ...over };
}
