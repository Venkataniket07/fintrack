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
}

export interface PartyList {
  items: Party[];
}
