import {
  addDays,
  daysIn,
  monthGrid,
  quickRanges,
  rangeLabel,
  rangeProblem,
  stepRange,
} from './range';

const TODAY = '2026-10-27';
const FIRST = '2025-11-01';

describe('quick ranges', () => {
  it('are the seven the page offers, each ending today or at the end of a month', () => {
    const got = Object.fromEntries(quickRanges(TODAY).map((r) => [r.id, [r.from, r.to]]));
    expect(got).toEqual({
      'this-month': ['2026-10-01', TODAY],
      'last-month': ['2026-09-01', '2026-09-30'],
      'last-3': ['2026-08-01', TODAY],
      'last-quarter': ['2026-07-01', '2026-09-30'],
      'financial-year': ['2026-04-01', TODAY],
      'this-year': ['2026-01-01', TODAY],
      'last-12': ['2025-10-28', TODAY],
    });
  });

  it('a financial year that began last calendar year, and a quarter in the year before', () => {
    const got = Object.fromEntries(quickRanges('2026-02-10').map((r) => [r.id, [r.from, r.to]]));
    expect(got['financial-year']).toEqual(['2025-04-01', '2026-02-10']);
    expect(got['last-quarter']).toEqual(['2025-10-01', '2025-12-31']);
    expect(got['last-3']).toEqual(['2025-12-01', '2026-02-10']);
    expect(got['last-month']).toEqual(['2026-01-01', '2026-01-31']);
  });

  it('none passes a year or today, on any day of the year', () => {
    for (let n = 0; n < 800; n++) {
      const today = addDays('2024-01-01', n);
      for (const r of quickRanges(today)) {
        expect(rangeProblem(r.from, r.to, today), `${r.id} on ${today}`).toBeNull();
      }
    }
  });
});

describe('days', () => {
  it('adds and counts days across month, year and leap-day boundaries', () => {
    expect(addDays('2026-10-27', 5)).toBe('2026-11-01');
    expect(addDays('2026-01-01', -1)).toBe('2025-12-31');
    expect(addDays('2024-02-28', 1)).toBe('2024-02-29');
    expect(daysIn('2026-10-01', '2026-10-27')).toBe(27);
    expect(daysIn('2025-11-01', '2026-10-31')).toBe(365);
  });
});

describe('range problems', () => {
  it('has none for a range up to today and a year', () => {
    expect(rangeProblem('2025-10-28', TODAY, TODAY)).toBeNull();
  });

  it('refuses a day after today', () => {
    expect(rangeProblem('2026-10-01', '2026-10-28', TODAY)).toBe('future');
  });

  it('keeps the older problems', () => {
    expect(rangeProblem('', TODAY, TODAY)).toBe('incomplete');
    expect(rangeProblem('2026-10-05', '2026-10-01', TODAY)).toBe('reversed');
    expect(rangeProblem('2025-10-01', TODAY, TODAY)).toBe('too_long');
  });
});

describe('range label', () => {
  const label = (f: string, t: string) => rangeLabel(f, t, TODAY);

  it('a whole month is the month and year', () => {
    expect(label('2026-09-01', '2026-09-30')).toBe('Sep 2026');
  });

  it('the month so far is the days of it', () => {
    expect(label('2026-10-01', TODAY)).toBe('1–27 Oct 2026');
  });

  it('whole months across a span', () => {
    expect(label('2026-07-01', '2026-09-30')).toBe('Jul – Sep 2026');
    expect(label('2025-11-01', '2026-10-31')).toBe('Nov 2025 – Oct 2026');
  });

  it('days inside one month, and across months', () => {
    expect(label('2026-10-05', '2026-10-20')).toBe('5–20 Oct 2026');
    expect(label('2026-08-01', TODAY)).toBe('1 Aug – 27 Oct 2026');
    expect(label('2025-10-28', TODAY)).toBe('28 Oct 2025 – 27 Oct 2026');
  });
});

describe('stepping a range', () => {
  const step = (f: string, t: string, dir: -1 | 1) => stepRange(f, t, TODAY, FIRST, dir);

  it('a month moves by a month, the month so far moves to a whole month', () => {
    expect(step('2026-10-01', TODAY, -1)).toEqual({ from: '2026-09-01', to: '2026-09-30' });
    expect(step('2026-08-01', '2026-08-31', 1)).toEqual({ from: '2026-09-01', to: '2026-09-30' });
  });

  it('stepping forward into the current month stops at today', () => {
    expect(step('2026-09-01', '2026-09-30', 1)).toEqual({ from: '2026-10-01', to: TODAY });
  });

  it('three months move by three months', () => {
    expect(step('2026-07-01', '2026-09-30', -1)).toEqual({ from: '2026-04-01', to: '2026-06-30' });
    expect(step('2026-04-01', '2026-06-30', 1)).toEqual({ from: '2026-07-01', to: '2026-09-30' });
  });

  it('other ranges move by their own length in days', () => {
    expect(step('2026-10-05', '2026-10-14', -1)).toEqual({ from: '2026-09-25', to: '2026-10-04' });
    expect(step('2026-10-05', '2026-10-14', 1)).toEqual({ from: '2026-10-15', to: '2026-10-24' });
  });

  it('has nothing after today', () => {
    expect(step('2026-10-01', TODAY, 1)).toBeNull();
    expect(step('2026-10-18', TODAY, 1)).toBeNull();
  });

  it('has nothing before the first statement', () => {
    expect(step('2025-11-01', '2025-11-30', -1)).toBeNull();
    expect(step('2025-11-01', '2025-11-10', -1)).toBeNull();
  });

  it('with no first date given, goes back as far as asked', () => {
    expect(stepRange('2020-01-01', '2020-01-31', TODAY, null, -1)).toEqual({
      from: '2019-12-01',
      to: '2019-12-31',
    });
  });

  it('a step never makes a range longer than a year', () => {
    const year = quickRanges(TODAY).find((r) => r.id === 'last-12')!;
    const back = stepRange(year.from, year.to, TODAY, null, -1)!;
    expect(rangeProblem(back.from, back.to, TODAY)).toBeNull();
  });
});

describe('month grid', () => {
  it('is six weeks starting on Sunday, with the days around the month', () => {
    const grid = monthGrid(2026, 10);
    expect(grid).toHaveLength(6);
    expect(grid.every((week) => week.length === 7)).toBe(true);
    expect(grid[0][0]).toBe('2026-09-27');
    expect(grid[0][4]).toBe('2026-10-01');
    expect(grid[5][6]).toBe('2026-11-07');
  });

  it('starts on the 1st when the month does', () => {
    expect(monthGrid(2026, 11)[0][0]).toBe('2026-11-01');
  });
});
