import { dayLabel, formatIsoDate, instant, IsoDatePipe, localDay } from './date';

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

describe('localDay', () => {
  const IST = 'Asia/Kolkata';

  it('gives the viewer day of a UTC instant: 20:00 UTC is already the next day in India', () => {
    expect(localDay('2026-10-20T20:00:00+00:00', IST)).toBe('2026-10-21');
    expect(localDay('2026-10-20T20:00:00Z', IST)).toBe('2026-10-21');
  });

  it('keeps the day when the instant is the same day there, and moves it back west of Greenwich', () => {
    expect(localDay('2026-10-20T08:15:00Z', IST)).toBe('2026-10-20');
    expect(localDay('2026-10-20T02:00:00Z', 'America/Los_Angeles')).toBe('2026-10-19');
  });

  it('turns over at 18:30 UTC, which is midnight in India', () => {
    expect(localDay('2026-10-20T18:29:59Z', IST)).toBe('2026-10-20');
    expect(localDay('2026-10-20T18:30:00Z', IST)).toBe('2026-10-21');
  });

  it('crosses a month and a year end', () => {
    expect(localDay('2026-12-31T19:00:00Z', IST)).toBe('2027-01-01');
  });

  it('leaves a plain date alone, as it is no instant, and gives a bad value back cut to ten characters', () => {
    expect(localDay('2026-10-20', 'America/Los_Angeles')).toBe('2026-10-20');
    expect(localDay('not a date at all')).toBe('not a date');
  });

  it('feeds formatIsoDate', () => {
    expect(formatIsoDate(localDay('2026-10-20T20:00:00+00:00', IST))).toBe('21 Oct 2026');
  });
});

describe('instant', () => {
  const IST = 'Asia/Kolkata';
  const now = new Date('2026-11-25T08:00:00+00:00'); // 13:30 in Kolkata

  it('gives only the time for a moment on the same day, in the time zone of the viewer', () => {
    expect(instant('2026-11-25T06:12:00.000000+00:00', now, IST)).toBe('11:42');
  });

  it('adds the day for another one, and the day is the local one', () => {
    expect(instant('2026-11-24T21:00:00+00:00', now, IST)).toBe('02:30'); // already the 25th in Kolkata, so today
    expect(instant('2026-11-24T17:00:00+00:00', now, IST)).toBe('24 Nov 22:30');
    expect(instant('2026-10-26T12:00:00+00:00', now, IST)).toBe('26 Oct 17:30');
  });

  it('shows a dash for a bad stamp', () => {
    expect(instant('nonsense', now, IST)).toBe('—');
  });
});
