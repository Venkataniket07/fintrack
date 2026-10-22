import { Pipe, PipeTransform } from '@angular/core';

export interface InrOptions {
  // Drop ".00" on whole-rupee amounts (summary cards only; tables keep two decimals).
  whole?: boolean;
  // Prefix credits with "+" (debits always get the minus sign).
  signed?: boolean;
}

const MINUS = '−';
const grouping = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });

// Integer paise to "₹3,35,350.00". The rupee and paise parts are split with integer maths,
// so no float division touches the amount; Intl only groups the whole rupees.
export function formatInr(paise: number | null | undefined, opts: InrOptions = {}): string {
  if (paise == null) return '—';
  if (!Number.isSafeInteger(paise)) return 'Invalid amount';
  const abs = Math.abs(paise);
  const cents = abs % 100;
  const rupees = grouping.format((abs - cents) / 100);
  const fraction = opts.whole && cents === 0 ? '' : `.${String(cents).padStart(2, '0')}`;
  const sign = paise < 0 ? MINUS : opts.signed && paise > 0 ? '+' : '';
  return `${sign}₹${rupees}${fraction}`;
}

@Pipe({ name: 'inr' })
export class InrPipe implements PipeTransform {
  transform(paise: number | null | undefined, opts?: InrOptions): string {
    return formatInr(paise, opts);
  }
}
