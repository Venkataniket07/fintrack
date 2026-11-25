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

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

// "Tue 27 Oct 2026": the weekday comes from the date's own year, month and day, so no time zone can change it.
export function dayLabel(iso: string): string {
  const m = ISO.exec(iso);
  if (!m || Number(m[2]) < 1 || Number(m[2]) > 12) return 'Invalid date';
  const weekday = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]))).getUTCDay();
  return `${WEEKDAYS[weekday]} ${formatIsoDate(iso)}`;
}

// "26 Oct", with the year when it is not this one; the day in the viewer's own time zone, from a UTC timestamp.
export function checkedDay(at: string): string {
  const d = new Date(at);
  const thisYear = d.getFullYear() === new Date().getFullYear();
  return new Intl.DateTimeFormat('en-GB', {
    day: 'numeric',
    month: 'short',
    ...(thisYear ? {} : { year: 'numeric' }),
  }).format(d);
}

export function localDay(at: string, timeZone?: string): string {
  if (ISO.test(at)) return at;
  const d = new Date(at);
  if (Number.isNaN(d.getTime())) return at.slice(0, 10);
  const parts = new Intl.DateTimeFormat('en-CA', { year: 'numeric', month: '2-digit', day: '2-digit', timeZone }).formatToParts(d);
  const part = (type: string) => parts.find((p) => p.type === type)?.value ?? '';
  return `${part('year')}-${part('month')}-${part('day')}`;
}

// "11:42" for a moment today, "26 Oct 11:42" for an earlier or later day, in the viewer's own time zone, from a UTC timestamp.
export function instant(at: string, now: Date = new Date(), timeZone?: string): string {
  const d = new Date(at);
  if (Number.isNaN(d.getTime())) return '—';
  const time = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone }).format(d);
  return localDay(d.toISOString(), timeZone) === localDay(now.toISOString(), timeZone)
    ? time
    : `${new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', timeZone }).format(d)} ${time}`;
}

@Pipe({ name: 'isoDate' })
export class IsoDatePipe implements PipeTransform {
  transform(iso: string | null | undefined): string {
    return formatIsoDate(iso);
  }
}
