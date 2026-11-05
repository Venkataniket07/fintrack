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

// A row nobody has been given whose cleaned name equals the person's name or a name on their rows. Mirrors
// GET /api/people/{id}/name-suggestions.
export interface NameSuggestion {
  id: number;
  payee_id: number | null;
  payee_name: string | null;
  txn_date: string;
  direction: 'debit' | 'credit';
  amount_paise: number;
  narration: string;
  matched: 'name' | 'linked_row'; // the person's own name, or a name on a row already given to them
}

export interface NameSuggestionPage {
  items: NameSuggestion[];
  total: number;
}

// A person whose name a row carries. Mirrors GET /api/people/row-suggestions/{id}.
export interface PersonFit {
  person_id: number;
  name: string;
  matched: 'name' | 'linked_row'; // the person's own name, or a name on a row already given to them
  score: number; // 0 to 100: the points of the reasons added up
  reasons: { points: number; text: string }[]; // strongest first
}

export interface PersonFitList {
  items: PersonFit[];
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
