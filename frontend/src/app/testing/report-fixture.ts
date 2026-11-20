import { InvestedGroup, PayeeLine, ReportGroup, ReportSummary } from '../models/report';

type LineInput = {
  key: string | null;
  label: string;
  count: number;
  amount_paise: number;
  pending_count?: number;
  pending_paise?: number;
};

export function group(lines: LineInput[] = []): ReportGroup {
  return {
    total_paise: lines.reduce((t, l) => t + l.amount_paise, 0),
    count: lines.reduce((t, l) => t + l.count, 0),
    lines: lines.map((l) => ({ pending_count: 0, pending_paise: 0, ...l })),
  };
}

export function investedGroup(lines: LineInput[] = [], payees: PayeeLine[] = []): InvestedGroup {
  return { ...group(lines), payees };
}

// An invented month to date with every part filled; override what the test is about.
export function summary(over: Partial<ReportSummary> = {}): ReportSummary {
  return {
    date_from: '2026-10-01',
    date_to: '2026-10-26',
    has_imports: true,
    income: group([
      { key: 'salary', label: 'Salary', count: 1, amount_paise: 9000000 },
      { key: 'refund', label: 'Refund', count: 1, amount_paise: 100000 },
    ]),
    expense: group([
      { key: 'groceries', label: 'Groceries', count: 3, amount_paise: 300000 },
      { key: 'food_dining', label: 'Food & Dining', count: 1, amount_paise: 100000 },
      { key: null, label: 'Untagged', count: 2, amount_paise: 100000 },
    ]),
    investment: {
      invested: investedGroup(
        [{ key: 'investments', label: 'Investments', count: 1, amount_paise: 2000000 }],
        [{ party_id: 7, name: 'Test Fund One', count: 1, amount_paise: 2000000 }],
      ),
      redeemed: group([{ key: 'investments', label: 'Investments', count: 1, amount_paise: 500000 }]),
    },
    excluded: {
      count: 2,
      debit_paise: 250000,
      credit_paise: 250000,
      lines: [
        { reason: 'confirmed_transfer', key: null, label: 'Confirmed transfers', count: 2, debit_paise: 250000, credit_paise: 250000 },
      ],
    },
    pending: { count: 0, amount_paise: 0 },
    coverage: [{ account_id: 1, account_name: 'Test Savings', last_covered: '2026-10-26', missing: [] }],
    unknown_category: [],
    ...over,
  };
}
