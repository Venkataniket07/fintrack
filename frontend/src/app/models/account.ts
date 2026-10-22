// Mirrors the /api/accounts responses one-to-one. Money is integer paise, dates are ISO text.

export type AccountKind = 'savings' | 'current' | 'deposit' | 'cash' | 'credit_card';
export type SnapshotSource = 'statement_header' | 'statement_footer' | 'manual';
export type HolderNameStatus = 'suggested' | 'confirmed' | 'rejected';

// A balance observed on a date. Observed, never computed.
export interface Snapshot {
  snapshot_date: string;
  balance_paise: number;
  source: SnapshotSource;
}

export interface Account {
  id: number;
  kind: AccountKind;
  bank: string | null;
  name: string;
  account_no_masked: string | null;
  parent_account_id: number | null;
  snapshot: Snapshot | null;
  // The name a statement printed, offered as the user's own name until they decide.
  holder_name: string | null;
  holder_name_status: HolderNameStatus | null;
}
