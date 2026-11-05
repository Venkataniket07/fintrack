import { Category } from '../models/category';
import { Person } from '../models/person';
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
    transfer_score: null,
    person_suggested: false,
    note: null,
    payee_id: null,
    payee_name: null,
    person_id: null,
    person_name: null,
    person_source: null,
    description: 'Test Shop Two',
    ...over,
  };
}

export function page(items: Transaction[], over: Partial<TransactionPage> = {}): TransactionPage {
  return {
    items,
    total: items.length,
    amount_paise: items.reduce((n, t) => n + t.amount_paise, 0),
    limit: 50,
    offset: 0,
    ...over,
  };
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

// An invented person.
export function person(over: Partial<Person> = {}): Person {
  return { id: 1, name: 'Test Person One', count: 0, ...over };
}
