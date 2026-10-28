// Mirrors GET /api/categories one-to-one.
export interface Category {
  key: string;
  label: string;
  kind: 'income' | 'expense' | 'transfer' | 'investment';
  keywords: string[];
  channels: string[];
  exclude_from_spend: boolean;
}

// Mirrors GET /api/categories/problem: why categories.yaml was set aside at startup, or null.
export interface RulesProblem {
  file: string;
  line: number | null;
  detail: string;
  text: string; // "categories.yaml has a problem on line 42: ..."
}
