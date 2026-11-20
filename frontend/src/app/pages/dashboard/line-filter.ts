import { ExcludedLine } from '../../models/report';
import { TransactionFilter } from '../../models/transaction';
import { NO_FILTER, UNCATEGORISED } from '../../transactions.service';

// A left-out line: the rows of a category marked "not spending", or of a category no longer in the file (both sides,
// not in a confirmed transfer), or every row of a confirmed transfer.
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
