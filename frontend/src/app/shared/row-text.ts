import { RowFlag, TransferMark } from '../models/transaction';

// What a flag means, in words; a flag is never shown by colour alone.
export const FLAG_TEXT: Record<RowFlag, string> = {
  'balance-break': 'Balance break: the balance does not follow from the row before',
  'long-narration': 'Long narration: it may hold text that is not part of this row',
  'header-text': 'Header text: a statement heading read as a row',
};

// What a transfer mark means for the totals, in words.
export function markText(mark: TransferMark): string {
  return mark === 'confirmed'
    ? 'Transfer: confirmed, left out of totals'
    : 'Transfer: suggested, not yet applied';
}
