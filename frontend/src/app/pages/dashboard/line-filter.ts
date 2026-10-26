import { ExcludedLine, ReportLine } from '../../models/report';
import { TransactionFilter } from '../../models/transaction';
import { NO_FILTER, UNCATEGORISED } from '../../transactions.service';

// The dashboard's tables, by the id the page gives each: expense and income are the two sides of spending
// and earning, invested and redeemed the two sides of investments.
export type SectionId = 'expense' | 'invested' | 'redeemed' | 'income';

const SIDE: Record<SectionId, 'debit' | 'credit'> = {
  expense: 'debit',
  invested: 'debit',
  redeemed: 'credit',
  income: 'credit',
};

// The list filter that returns exactly the rows behind one line of a total: its category (or the rows with
// none), the side of the money, and only rows in no confirmed transfer, which is what the totals count.
export function sectionLineFilter(id: SectionId, line: ReportLine, from: string, to: string): TransactionFilter {
  return {
    ...NO_FILTER,
    date_from: from,
    date_to: to,
    category: line.key ?? UNCATEGORISED,
    direction: SIDE[id],
    transfer: 'not_confirmed',
  };
}

// A left-out line: the rows of a category marked "not spending" (both sides, not in a confirmed transfer), or
// every row of a confirmed transfer.
export function excludedLineFilter(line: ExcludedLine, from: string, to: string): TransactionFilter {
  if (line.reason === 'confirmed_transfer') {
    return { ...NO_FILTER, date_from: from, date_to: to, transfer: 'confirmed' };
  }
  return {
    ...NO_FILTER,
    date_from: from,
    date_to: to,
    category: line.key ?? UNCATEGORISED,
    transfer: 'not_confirmed',
  };
}
