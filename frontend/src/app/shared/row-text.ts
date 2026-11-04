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

// Up to two capital letters from a name, for the circle at the start of a row.
export function initials(name: string): string {
  const words = name.replace(/[^A-Za-z ]/g, ' ').trim().split(/\s+/).filter(Boolean);
  const letters = words.length > 1 ? words[0][0] + words[1][0] : (words[0] ?? '?').slice(0, 2);
  return letters.toUpperCase();
}

// A hue from 0 to 359 that depends only on the name, so one person keeps one colour.
export function hueOf(name: string): number {
  let h = 0;
  for (const c of name) h = (h * 31 + c.charCodeAt(0)) % 360;
  return h;
}
