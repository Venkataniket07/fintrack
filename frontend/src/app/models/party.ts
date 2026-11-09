// Mirrors GET /api/parties one-to-one.
export type PartyKind = 'self' | 'person' | 'merchant' | 'institution';

export interface Party {
  id: number;
  kind: PartyKind;
  name: string;
  count: number; // rows given to this party
  debit_paise: number; // raw totals of those rows; nothing is left out here
  credit_paise: number;
  aliases: number;
  linked: LinkedPerson[]; // the people some of this payee's rows were given to, most rows first
}

export interface LinkedPerson {
  person_id: number;
  name: string;
  rows: number; // rows of this payee given to that person
}

// A payee the user said is them, with the save that undoes it. Mirrors GET /api/people/mine.
export interface MarkedPayee {
  payee_id: number;
  payee_name: string;
  save_id: number;
  saved_at: string; // an ISO timestamp
}

export interface MarkedPayeeList {
  items: MarkedPayee[];
}

// The answer to marking a payee as the user's own: `save_id` undoes it.
export interface PayeeMarked {
  save_id: number;
}

export interface PartyList {
  items: Party[];
}

// One reason an offer was made, with the points it adds to the score.
export interface OfferReason {
  points: number;
  text: string;
}

// One payee offered for a merge into another because both belong to one known business.
export interface SameBusiness {
  business_key: string;
  business_name: string;
  source: Party; // merged into the target if the user says yes
  target: Party;
  score?: number; // 0 to 100: the points of the reasons added up; absent from a server older than the page
  reasons?: OfferReason[];
}

// One payee offered for a merge into another of the same kind because their names fit. Level 1 is the same name once
// cleaned; level 2 is the same words in another order, initials or one letter off.
export interface SimilarName {
  level: 1 | 2;
  source: Party; // merged into the target if the user says yes
  target: Party;
  score?: number;
  reasons?: OfferReason[];
}

export interface SimilarNameList {
  items: SimilarName[];
}

// What the "May be one" card offers: a known business, or names that fit.
export type Offer = SameBusiness | SimilarName;

// A link or a merge the user can still undo. Mirrors GET /api/people/recent, newest first.
export interface RecentChange {
  kind: 'link' | 'merge';
  id: number; // the save to undo (link) or the merge (merge)
  at: string; // an ISO timestamp
  name: string; // the person the rows went to, or the payee the other was merged into
  source: string | null; // merge: the payee that was merged away
  payees: string[]; // link: the payees whose rows were given, most rows first, three at most
  rows: number;
  upi_ids: number; // link: UPI IDs now the person's
  names: number; // merge: names moved
}

export interface RecentChangeList {
  items: RecentChange[];
}

// The answer to "keep these two apart", or to taking it back.
export interface KeptApart {
  id: number;
  other: number;
}

export interface SameBusinessList {
  items: SameBusiness[];
}

// A recurring payment both payees have: after the merge it is the target's.
export interface SharedSeries {
  account_id: number;
  account_name: string;
  direction: 'debit' | 'credit';
  cadence: string;
  amount_paise: number;
  source_status: string;
  target_status: string;
}

export interface MergePreview {
  series_before: number;
  series_after: number;
  shared: SharedSeries[];
}

// The target with its new totals, and the number to undo the merge with.
export interface Merged extends Party {
  merge_id: number;
}

export interface Unmerged {
  source_id: number;
  restored: number;
  kept: { kind: string; ref_id: number }[]; // changed since the merge, so left with the target
}
