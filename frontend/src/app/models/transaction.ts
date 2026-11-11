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
  transfer_score: number | null; // how strong that link's match is, 0 to 100
  person_suggested: boolean; // the row has no person and its popup would suggest one
  person_source: 'manual' | 'link' | null; // who set the person: the user, or a link the user saved
  note: string | null; // the user's own text, 1 to 500 characters
  payee_id: number | null; // who the narration names, found by the app
  payee_name: string | null;
  person_id: number | null; // who the user says the money went to or came from, apart from the payee
  person_name: string | null;
  description: string; // the short line for lists: the person, else the counterparty, else the cleaned narration
}

export interface TransactionPage {
  items: Transaction[];
  total: number; // rows matching the filters, not only this page
  amount_paise: number; // the amounts of every matching row added up, debits and credits alike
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

// What a row held before a bulk apply: its category key (or person id) and where that came from.
export interface Earlier {
  id: number;
  value: string | number | null;
  source: string | null;
}

// The answer to applying a choice to several rows: how many changed, and what each held before, for Undo.
export interface Applied {
  changed: number;
  previous: Earlier[];
}

// Which rows the transfer filter keeps: '' all, none (in no transfer), suggested, confirmed, or not_confirmed
// (in no confirmed transfer: what the report totals count).
export type TransferFilter = '' | 'none' | 'suggested' | 'confirmed' | 'not_confirmed';

// '' keeps both sides of the money.
export type DirectionFilter = '' | Direction;

// Which kind of row the list keeps, by the rules the totals use: spend, income, investment, transfer (what the
// totals leave out), or review (no category, a flag, or a suggested transfer, and no confirmed one). '' keeps all.
export type KindFilter = '' | 'spend' | 'income' | 'invest' | 'transfer' | 'review';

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
  direction: DirectionFilter;
  kind: KindFilter;
  party_id?: number | null; // the payee on the row, not the person; left out for all
  involving_id?: number | null; // rows naming the party as payee or as person; left out for all
  q?: string; // words typed by the user; the rows keep each in the payee, person, note or narration
}
