// Mirrors the /api/imports history, coverage, file and undo responses one-to-one. Money is integer paise,
// dates are ISO text.
import { BalanceStatus } from './import';

export interface HistoryItem {
  id: number;
  account_id: number;
  account_name: string;
  bank: string;
  file_name: string;
  file_type: string;
  file_size: number | null; // null: made before original files were kept
  period_from: string | null;
  period_to: string | null;
  rows_new: number;
  rows_duplicate: number;
  balance_check: BalanceStatus;
  balance_breaks: number;
  breaks_accepted: boolean; // imported although the balance check failed
  status: 'active' | 'undone';
  created_at: string; // ISO 8601 UTC
  undone_at: string | null;
  file_stored: boolean; // kept, not deleted by the user, and still on disk
  file_deleted_at: string | null;
}

export interface CoverageRange {
  period_from: string;
  period_to: string;
}

// Dates no statement covers, between two ranges.
export interface CoverageGap {
  period_from: string;
  period_to: string;
  days: number;
  closing_paise: number | null; // closing balance of the statement before the gap
  opening_paise: number | null; // opening balance of the one after it
  balances_match: boolean | null; // false: something is missing; null: a balance is unknown
}

// Two statements that meet, where the closing balance of the first is not the opening one of the next.
export interface CoverageJump {
  previous_import_id: number;
  next_import_id: number;
  previous_to: string;
  next_from: string;
  closing_paise: number;
  opening_paise: number;
}

export interface AccountCoverage {
  account_id: number;
  account_name: string;
  bank: string | null;
  imports: number;
  ranges: CoverageRange[];
  gaps: CoverageGap[];
  jumps: CoverageJump[];
}

export interface FileDeleted {
  imports_marked: number;
  file_removed: boolean;
}

// What undoing an import would drop of the user's own choices (GET /api/imports/{id}/undo-preview).
export interface UndoPreview {
  import_id: number;
  manual_category_rows: number;
  note_rows: number;
  manual_person_rows: number;
  rows_edited: number; // rows with a manual category, a note or a manual person
  rejected_pairs: number;
}

export interface UndoResult {
  import_id: number;
  rows_removed: number;
  rows_kept: number; // rows another import still carries
  snapshots_removed: number;
  confirmed_links_removed: number;
  other_links_removed: number;
}
