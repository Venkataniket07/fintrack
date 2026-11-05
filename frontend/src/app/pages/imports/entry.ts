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

// The decision for a statement that needs none: one account is decided (matched by the file, or chosen by the user
// from those it could go into, never over a match), the bank is known, the layout fits, the balance check did not
// fail, it was not imported before, there is no new account or deposit balance to record, and it has new rows.
// Anything else is left to the user on the file's card.
export function autoChoice(p: Preview, chosen: number | null): CommitChoice | null {
  if (p.bank === null || p.layout_changed !== null || p.already_imported !== null) return null;
  if (p.balance.status === 'fail' || p.deposit !== null) return null;
  const a = p.account;
  let id: number | null = null;
  let duplicates = 0;
  if (a.status === 'matched' && a.account_id !== null) {
    id = a.account_id;
    duplicates = p.rows_duplicate ?? 0;
  } else if (a.status === 'choose' && chosen !== null) {
    const c = a.candidates.find((x) => x.account_id === chosen);
    if (c) {
      id = c.account_id;
      duplicates = c.rows_duplicate;
    }
  }
  if (id === null) return null;
  const fresh = p.rows - duplicates;
  if (fresh <= 0) return null;
  return { account_id: id, accept_breaks: false, skip_deposit: false, expected_rows_new: fresh };
}
