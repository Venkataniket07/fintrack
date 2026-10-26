// Mirrors GET /api/reports/summary one-to-one. Money is integer paise, dates are ISO text.

// One category in a total. `key` is null for the "Uncategorised" line.
export interface ReportLine {
  key: string | null;
  label: string;
  count: number;
  amount_paise: number;
}

export interface ReportGroup {
  total_paise: number;
  count: number;
  lines: ReportLine[]; // largest first, uncategorised last
}

export interface ReportInvestment {
  invested: ReportGroup; // money put in (debits)
  redeemed: ReportGroup; // money taken out (credits); never income
}

export interface ExcludedLine {
  reason: 'confirmed_transfer' | 'category';
  key: string | null;
  label: string;
  count: number;
  debit_paise: number;
  credit_paise: number;
}

// Rows left out of every total. Debits and credits are not netted.
export interface ReportExcluded {
  count: number;
  debit_paise: number;
  credit_paise: number;
  lines: ExcludedLine[];
}

// Suggested transfers with a row in the period: still counted in the totals until confirmed.
export interface ReportPending {
  count: number;
  amount_paise: number;
}

export interface MissingRange {
  date_from: string;
  date_to: string;
}

export interface AccountCover {
  account_id: number;
  account_name: string;
  last_covered: string | null; // null: no statement imported for the account
  missing: MissingRange[]; // dates of the period no statement covers
}

export interface ReportSummary {
  date_from: string;
  date_to: string;
  has_imports: boolean;
  income: ReportGroup;
  expense: ReportGroup;
  investment: ReportInvestment;
  excluded: ReportExcluded;
  pending: ReportPending;
  coverage: AccountCover[];
}
