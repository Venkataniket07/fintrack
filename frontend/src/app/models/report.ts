// Mirrors GET /api/reports/summary one-to-one. Money is integer paise, dates are ISO text.

// One category in a total. `key` is null for the "Untagged" line.
export interface ReportLine {
  key: string | null;
  label: string;
  count: number;
  amount_paise: number;
  pending_count: number; // of these rows, the legs of a suggested transfer that waits; counted in the line
  pending_paise: number;
}

export interface ReportGroup {
  total_paise: number;
  count: number;
  lines: ReportLine[]; // largest first, uncategorised last
}

// Money put in, also by payee: largest first, those with no payee last.
export interface PayeeLine {
  party_id: number | null;
  name: string | null;
  count: number;
  amount_paise: number;
}

export interface InvestedGroup extends ReportGroup {
  payees: PayeeLine[];
}

export interface ReportInvestment {
  invested: InvestedGroup; // money put in (debits)
  redeemed: ReportGroup; // money taken out (credits); never income
}

export interface ExcludedLine {
  reason: 'confirmed_transfer' | 'category' | 'unknown_category';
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
  // Rows whose category key is not in the category file (renamed or removed): in no total, listed by key.
  unknown_category: ExcludedLine[];
}

// Mirrors GET /api/reports/monthly: one calendar month of a range. A month the range cuts short holds only its days
// in the range (`date_from` to `date_to`), and equals the summary of those days.
// One account's share of a month, those with none left out; the accounts add up to the month.
export interface MonthAccountTotals {
  account_id: number;
  name: string;
  spend_paise: number;
  income_paise: number;
  invested_paise: number; // money put in
}

export interface MonthTotals {
  month: string; // YYYY-MM
  date_from: string;
  date_to: string;
  spend_paise: number;
  spend_count: number;
  income_paise: number;
  income_count: number;
  invested_paise: number; // money put in
  invested_count: number;
  accounts: MonthAccountTotals[];
  // What the imported statements cover of the days it holds. A day is covered only when every statement account in
  // scope has a statement for it, so `covered_days` is the days with no account missing (one account's gap lowers it
  // however complete the others are). `none` is a month with no statement at all, so its zeros are missing data, not
  // spending that did not happen.
  days: number;
  covered_days: number;
  coverage: 'full' | 'partial' | 'none';
}

export interface MonthlyReport {
  months: MonthTotals[];
}
