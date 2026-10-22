import { formatIsoDate, IsoDatePipe } from './date';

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
