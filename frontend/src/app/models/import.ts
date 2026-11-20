// Mirrors the /api/imports/preview and /api/imports/commit responses one-to-one. Money is integer paise,
// dates are ISO text.
import { AccountKind } from './account';

export type BalanceStatus = 'pass' | 'fail' | 'not_run';
export type AccountStatus = 'matched' | 'choose' | 'proposed' | 'needs_bank';

export interface RowBreak {
  row: number; // 1-based, in file order
  txn_date: string;
  debit_paise: number;
  credit_paise: number;
  balance_paise: number | null;
}

// One figure the bank printed against what the parsed rows give (paise, or a count for "... count").
export interface FooterCheck {
  name: string;
  ok: boolean;
  expected: number;
  got: number;
}

export interface Balance {
  status: BalanceStatus;
  breaks: RowBreak[];
  footer: FooterCheck[];
  unreadable: string[];
  problem_count: number;
}

export interface Totals {
  debit_paise: number;
  credit_paise: number;
  debit_count: number;
  credit_count: number;
  opening_paise: number | null;
  closing_paise: number | null;
}

export interface NewAccount {
  kind: AccountKind;
  name: string;
  bank: string;
  account_no_masked: string | null;
  parent_account_id: number | null;
}

export interface Candidate {
  account_id: number;
  name: string;
  account_no_masked: string | null;
  rows_duplicate: number;
}

export interface AccountChoice {
  status: AccountStatus;
  account_id: number | null; // set when matched
  candidates: Candidate[];
  proposal: NewAccount | null;
}

export interface DepositChoice {
  account_id: number | null; // an existing deposit under the matched account
  proposal: NewAccount | null;
  balance_paise: number; // printed in the header; a dated snapshot only
  balance_date: string;
  ambiguous: boolean; // several deposits under the account: none gets the balance
}

export interface ImportRef {
  id: number;
  account_id: number;
  created_at: string; // ISO 8601 UTC
}

export interface Preview {
  token: string;
  file_name: string;
  file_type: string;
  file_size: number;
  file_hash: string;
  bank: string | null;
  bank_source: 'detected' | 'user';
  bank_confidence: number | null;
  known_banks: string[];
  holder_name: string | null;
  account_no_masked: string | null;
  period_from: string;
  period_to: string;
  rows: number;
  totals: Totals;
  footer: Record<string, number>;
  balance: Balance;
  account: AccountChoice;
  deposit: DepositChoice | null;
  rows_new: number | null; // null while the account is not decided
  rows_duplicate: number | null;
  already_imported: ImportRef | null;
  layout_changed: string | null;
}

// The body of POST /api/imports/commit.
export interface CommitBody {
  token: string;
  account_id?: number;
  new_account?: { kind: AccountKind; name: string };
  bank?: string;
  accept_breaks?: boolean;
  expected_rows_new?: number;
  skip_deposit?: boolean;
}

export interface CommitResult {
  import_id: number;
  account_id: number;
  account_created: boolean;
  deposit_account_id: number | null;
  deposit_created: boolean;
  rows: number;
  rows_new: number;
  rows_duplicate: number;
  counts_changed: boolean;
  balance_check: BalanceStatus;
  breaks_accepted: boolean;
  file_stored: boolean;
  holder_name_suggested: boolean;
  account_number_saved: boolean;
  // The steps after the import (payees, suggestions): running in the background, finished, or failed and left for the next start.
  steps: StepsStatus;
}

export type StepsStatus = 'running' | 'done' | 'failed';

export interface ImportSteps {
  status: StepsStatus;
}

// {"code", "message"} as the API sends a refusal in `detail`.
export interface ImportFailure {
  code: string;
  message: string;
}
