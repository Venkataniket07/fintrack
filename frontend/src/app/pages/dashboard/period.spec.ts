import { lastMonth, oneYearLater, problemOf, thisMonth, toIso } from './period';

describe('dashboard period', () => {
  it('this month runs from the 1st to today', () => {
    expect(thisMonth('2026-10-26')).toEqual({ from: '2026-10-01', to: '2026-10-26' });
    expect(thisMonth('2026-10-01')).toEqual({ from: '2026-10-01', to: '2026-10-01' });
  });

  it('last month is the whole previous month, leap February and January included', () => {
    expect(lastMonth('2026-10-26')).toEqual({ from: '2026-09-01', to: '2026-09-30' });
    expect(lastMonth('2026-03-05')).toEqual({ from: '2026-02-01', to: '2026-02-28' });
    expect(lastMonth('2024-03-05')).toEqual({ from: '2024-02-01', to: '2024-02-29' });
    expect(lastMonth('2026-01-15')).toEqual({ from: '2025-12-01', to: '2025-12-31' });
  });

  it('pads years and months to ISO text', () => {
    expect(toIso(2026, 3, 4)).toBe('2026-03-04');
  });

  it('one year later keeps the date, and 29 February becomes 28 February', () => {
    expect(oneYearLater('2025-11-01')).toBe('2026-11-01');
    expect(oneYearLater('2024-02-29')).toBe('2025-02-28');
  });

  it('accepts a range of a year minus a day and refuses a year, as the API does', () => {
    expect(problemOf('2025-11-01', '2026-10-31')).toBeNull();
    expect(problemOf('2025-11-01', '2026-11-01')).toBe('too_long');
    expect(problemOf('2023-03-01', '2024-02-29')).toBeNull(); // a leap day inside the year
    expect(problemOf('2023-03-01', '2024-03-01')).toBe('too_long');
    expect(problemOf('2024-02-29', '2025-02-27')).toBeNull();
    expect(problemOf('2024-02-29', '2025-02-28')).toBe('too_long');
  });

  it('refuses a start after the end and a blank or half-typed date', () => {
    expect(problemOf('2026-10-05', '2026-10-04')).toBe('reversed');
    expect(problemOf('2026-10-05', '2026-10-05')).toBeNull();
    expect(problemOf('', '2026-10-05')).toBe('incomplete');
    expect(problemOf('2026-10-05', '2026-1')).toBe('incomplete');
  });
});
