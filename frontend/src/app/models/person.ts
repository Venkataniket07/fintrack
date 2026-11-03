// Mirrors GET /api/people one-to-one.
export interface Person {
  id: number;
  name: string;
  count: number; // rows that name this person
}

export interface PeopleList {
  items: Person[];
}

// One row of a payee, to tick on the link screen. Mirrors GET /api/people/link-rows.
export interface LinkRow {
  id: number;
  payee_id: number;
  payee_name: string;
  txn_date: string;
  direction: 'debit' | 'credit';
  amount_paise: number;
  narration: string;
  person_id: number | null; // the person the row has now
  person_name: string | null;
  hand_set: boolean; // the user chose this row's person (even "nobody"); a save skips it
}

export interface LinkRowList {
  items: LinkRow[];
}

export interface LinkSaved {
  save_id: number | null; // null when nothing needed changing
  linked: number;
  already: number;
  skipped_hand_set: number;
  owners_set: number;
}

export interface LinkUndone {
  restored: number;
  kept: number; // changed since the save, left as they are
  owners_removed: number;
}
