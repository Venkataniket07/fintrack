// Mirrors GET /api/categories one-to-one.
export interface Category {
  key: string;
  label: string;
  kind: 'income' | 'expense' | 'transfer' | 'investment';
  keywords: string[];
  channels: string[];
  exclude_from_spend: boolean;
}
