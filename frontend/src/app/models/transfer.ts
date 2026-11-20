// Mirrors the /api/transfers responses one-to-one. Money is integer paise, dates are ISO text.
import { Transaction } from './transaction';

// suggested: found by the matcher, waiting for the user. confirmed: applied. rejected: the user said no,
// and the matcher does not offer the pair again.
export type TransferStatus = 'suggested' | 'confirmed' | 'rejected';
export type TransferSource = 'matcher' | 'manual';

// One piece of evidence, in plain words. The text names no party, number or amount.
export interface TransferReason {
  code: string;
  text: string;
  points: number; // what it added to the match strength (negative: took from it)
}

// One leg. `transaction` is null when the leg is an own account with no statement row (an SBI deposit, cash).
export interface TransferSide {
  account_id: number;
  account_name: string;
  bank: string | null; // the account's bank profile, such as 'hdfc' or 'indian_bank'; null for cash
  last4: string | null; // the last four digits of its masked number
  transaction: Transaction | null;
}

export interface TransferLink {
  id: number;
  status: TransferStatus;
  source: TransferSource;
  score: number | null; // 0..100 for a suggestion; null for a link the user made by hand
  amount_paise: number;
  debit: TransferSide;
  credit: TransferSide;
  reasons: TransferReason[];
  created_at: string; // ISO 8601 UTC
  decided_at: string | null;
}

export type TransferCounts = Record<TransferStatus, number>;

export interface TransferPage {
  items: TransferLink[];
  total: number; // links with the status asked for
  counts: TransferCounts; // links in every status
  limit: number;
  offset: number;
  last_checked: string | null; // when transfers were last searched for, ISO 8601 UTC
}

export interface MatchResult {
  suggested: number; // pairs added
  sweeps: number; // SBI sweeps added
  cash: number; // ATM withdrawals and cash deposits linked to the cash account
}

// Link a row to an own account that has no statement, or to the opposite row of another account. One of the two.
export interface ManualLinkBody {
  transaction_id: number;
  other_transaction_id?: number;
  account_id?: number;
}

// Rows with the same amount on both sides and close dates, but no sign they are the user's own money. One
// answer per pair, for good; skipping is not an answer and is not sent.
export interface MissedPair {
  debit: TransferSide;
  credit: TransferSide;
  days_apart: number;
  score: number; // 0..100 from the amount, the days apart and the channel; no evidence, so it stays low
}

export interface MissedPage {
  items: MissedPair[];
  answered: number; // pairs the user has answered, yes or no
  size: number; // answered plus still-open pairs never pass this
}

export type MissAnswer = 'yes' | 'no';

export interface MissedAnswerBody {
  debit_transaction_id: number;
  credit_transaction_id: number;
  answer: MissAnswer;
}

export interface MissedUndoBody {
  debit_transaction_id: number;
  credit_transaction_id: number;
}

export interface MissedAnswerResult {
  link: TransferLink | null; // the link a "yes" made; null for "no"
  answered: number;
}

// A payee on rows of confirmed transfers that the user has not said anything about: "is this you?".
export interface OwnPayee {
  payee_id: number;
  payee_name: string;
  transfers: number; // confirmed transfers with a row that names one of its UPI IDs
  last_date: string;
}

export interface OwnPayeeList {
  items: OwnPayee[];
}

// `save_id` is what undoes a "yes"; a "no" has none.
export interface OwnPayeeAnswered {
  save_id: number | null; // what undoes a "yes"
  alias_ids: number[]; // the UPI IDs a "no" was kept for, which undo it; empty for a "yes"
}
