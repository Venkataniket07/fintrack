import { AccountKind } from '../../models/account';
import { CommitResult, Preview } from '../../models/import';

export type EntryStatus =
  | 'waiting' // chosen, not read yet
  | 'reading'
  | 'password' // an encrypted PDF that needs its password
  | 'failed' // could not be read, or the preview expired
  | 'ready' // previewed; nothing is saved yet
  | 'saving'
  | 'done';

// One chosen statement file, from choice to import. The page owns these; the card shows one.
export interface Entry {
  id: number;
  file: File;
  status: EntryStatus;
  preview: Preview | null;
  message: string; // why it failed, or why the last attempt was refused
  result: CommitResult | null;
  notSaved: CommitChoice | null; // the decision the ended session refused; Retry sends it once more
}

// What the user decided for one file; the page adds the token and the bank.
export interface CommitChoice {
  account_id?: number;
  new_account?: { kind: AccountKind; name: string };
  accept_breaks: boolean;
  skip_deposit: boolean;
  expected_rows_new?: number;
}
