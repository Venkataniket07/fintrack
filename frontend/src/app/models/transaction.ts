// Mirrors the /api/transactions responses one-to-one. Money is integer paise, dates are ISO text.

export type Direction = 'debit' | 'credit';
// What the bank's own columns do not explain about a row; each is shown in words.
export type RowFlag = 'balance-break' | 'long-narration' | 'header-text';
// none: no category yet. rule: chosen by categories.yaml. manual: chosen by the user, never replaced.
export type CategorySource = 'none' | 'rule' | 'manual';

// The suggested or confirmed transfer a row is in. A rejected one does not hold the row.
export type TransferMark = 'suggested' | 'confirmed';

export interface Transaction {
  id: number;
  account_id: number;
  txn_date: string;
  direction: Direction;
  amount_paise: number; // positive; `direction` says which side
  balance_paise: number | null; // the bank's running balance, as printed
  narration: string;
  ref_no: string | null;
  channel: string | null;
  flags: RowFlag[];
  category_key: string | null;
  category_source: CategorySource;
  transfer_link_id: number | null;
  transfer_status: TransferMark | null;
}

export interface TransactionPage {
  items: Transaction[];
  total: number; // rows matching the filters, not only this page
  limit: number;
  offset: number;
}

// Rows that look like one the user categorised: the same VPA, else the same cleaned name.
export interface SimilarRows {
  basis: 'vpa' | 'name' | null;
  match: string | null;
  count: number;
  items: Transaction[];
}

// Which rows the transfer filter keeps: '' all, none (in no transfer), suggested, or confirmed.
export type TransferFilter = '' | 'none' | 'suggested' | 'confirmed';

// The rows a link by hand could pair a row with: the opposite side, the same amount, another account, in no
// transfer. `items` holds the nearest in date; `count` is how many fit in all.
export interface LinkCandidates {
  count: number;
  items: Transaction[];
}

export interface TransactionFilter {
  account_id: number | null;
  date_from: string; // ISO, or '' for no limit
  date_to: string;
  category: string; // '' for all, UNCATEGORISED, or a category key
  flagged: boolean;
  transfer: TransferFilter;
}
