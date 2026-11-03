import { Party } from '../models/party';

export function party(over: Partial<Party> = {}): Party {
  return { id: 1, kind: 'merchant', name: 'Test Merchant One', count: 0, debit_paise: 0, credit_paise: 0, aliases: 0, linked: [], ...over };
}
