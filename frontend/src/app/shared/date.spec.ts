import { dayLabel, formatIsoDate, IsoDatePipe } from './date';

describe('formatIsoDate', () => {
  it('formats an ISO date as dd MMM yyyy without touching the time zone', () => {
    expect(formatIsoDate('2026-03-31')).toBe('31 Mar 2026');
    expect(formatIsoDate('2026-01-05')).toBe('05 Jan 2026');
    expect(formatIsoDate('2026-12-01')).toBe('01 Dec 2026');
  });

  it('shows a dash for a missing date and says so for a bad one', () => {
    expect(formatIsoDate(null)).toBe('—');
    expect(formatIsoDate(undefined)).toBe('—');
    for (const bad of ['', '31/03/2026', '2026-13-01', '2026-00-10', '2026-3-1', 'x']) {
      expect(formatIsoDate(bad)).toBe('Invalid date');
    }
  });

  it('is available as a pipe', () => {
    expect(new IsoDatePipe().transform('2026-03-31')).toBe('31 Mar 2026');
  });
});

describe('dayLabel', () => {
  it('puts the weekday before the date, read from the text so no time zone can move the day', () => {
    expect(dayLabel('2026-10-27')).toBe('Tue 27 Oct 2026');
    expect(dayLabel('2026-10-25')).toBe('Sun 25 Oct 2026');
    expect(dayLabel('2024-02-29')).toBe('Thu 29 Feb 2024');
    expect(dayLabel('2026-01-01')).toBe('Thu 01 Jan 2026');
  });

  it('says so for a bad date', () => {
    expect(dayLabel('31/03/2026')).toBe('Invalid date');
  });
});
