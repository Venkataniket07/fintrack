import { Pipe, PipeTransform } from '@angular/core';

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const ISO = /^(\d{4})-(\d{2})-(\d{2})$/;

// ISO "2026-03-31" to "31 Mar 2026". Read from the text, never through Date, so no time zone
// can move the day and "dd/mm/yyyy" is never guessed at.
export function formatIsoDate(iso: string | null | undefined): string {
  if (iso == null) return '—';
  const m = ISO.exec(iso);
  if (!m || Number(m[2]) < 1 || Number(m[2]) > 12) return 'Invalid date';
  return `${m[3]} ${MONTHS[Number(m[2]) - 1]} ${m[1]}`;
}

@Pipe({ name: 'isoDate' })
export class IsoDatePipe implements PipeTransform {
  transform(iso: string | null | undefined): string {
    return formatIsoDate(iso);
  }
}
