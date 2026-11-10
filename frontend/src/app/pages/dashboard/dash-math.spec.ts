import {
  coverageBars,
  deltaOf,
  previousLabel,
  previousPeriod,
  ringParts,
  waitingSplit,
  share,
  splitOf,
  trendMonths,
  trendWindow,
} from './dash-math';

describe('previousPeriod', () => {
  it('moves a whole month back one month', () => {
    expect(previousPeriod('2026-10-01', '2026-10-31')).toEqual({ from: '2026-09-01', to: '2026-09-30' });
  });

  it('moves a month so far to the same days of the month before', () => {
    expect(previousPeriod('2026-11-01', '2026-11-04')).toEqual({ from: '2026-10-01', to: '2026-10-04' });
  });

  it('clamps to the end of a shorter month', () => {
    expect(previousPeriod('2026-03-01', '2026-03-31')).toEqual({ from: '2026-02-01', to: '2026-02-28' });
    expect(previousPeriod('2026-03-01', '2026-03-30')).toEqual({ from: '2026-02-01', to: '2026-02-28' });
  });

  it('moves several whole months by that many months, across a year', () => {
    expect(previousPeriod('2026-01-01', '2026-03-31')).toEqual({ from: '2025-10-01', to: '2025-12-31' });
    expect(previousPeriod('2026-09-01', '2026-11-04')).toEqual({ from: '2026-06-01', to: '2026-08-04' });
  });

  it('moves any other range back by its own length', () => {
    // 365 days ending on the 4th of November: the 365 days before them
    expect(previousPeriod('2025-11-05', '2026-11-04')).toEqual({ from: '2024-11-05', to: '2025-11-04' });
    expect(previousPeriod('2026-10-10', '2026-10-19')).toEqual({ from: '2026-09-30', to: '2026-10-09' });
  });
});

describe('previousLabel', () => {
  it('drops the year of the range when the earlier period is in it too', () => {
    expect(previousLabel('2026-11-01', '2026-11-04', '2026-11-04')).toBe('1–4 Oct');
    expect(previousLabel('2026-10-01', '2026-10-31', '2026-11-04')).toBe('Sep');
  });

  it('keeps the year when it differs', () => {
    expect(previousLabel('2026-01-01', '2026-01-31', '2026-11-04')).toBe('Dec 2025');
  });
});

describe('deltaOf', () => {
  it('says nothing when both periods are empty', () => {
    expect(deltaOf(false, 0, 0)).toEqual({ tone: 'none', paise: 0, sign: '' });
  });

  it('says same when nothing changed', () => {
    expect(deltaOf(true, 500, 500)).toEqual({ tone: 'same', paise: 0, sign: '' });
  });

  it('is good when spends fall and bad when they rise', () => {
    expect(deltaOf(false, 800, 1000)).toEqual({ tone: 'good', paise: 200, sign: '−' });
    expect(deltaOf(false, 1200, 1000)).toEqual({ tone: 'bad', paise: 200, sign: '+' });
  });

  it('is good when income or investments rise and bad when they fall', () => {
    expect(deltaOf(true, 1200, 1000)).toEqual({ tone: 'good', paise: 200, sign: '+' });
    expect(deltaOf(true, 800, 1000)).toEqual({ tone: 'bad', paise: 200, sign: '−' });
  });

  it('counts a first figure after nothing as a change', () => {
    expect(deltaOf(true, 700, 0)).toEqual({ tone: 'good', paise: 700, sign: '+' });
  });
});

describe('splitOf', () => {
  it('has no split without income', () => {
    expect(splitOf(0, 100, 0)).toBeNull();
  });

  it('splits income into spends, invested and what is left', () => {
    const s = splitOf(100_000, 60_000, 15_000)!;
    expect(s.parts.map((p) => [p.name, p.paise])).toEqual([
      ['Spends', 60_000],
      ['Invested', 15_000],
      ['Left over', 25_000],
    ]);
    expect(s.base).toBe(100_000);
    expect(s.over).toBe(false);
  });

  it('says so when spends and investments passed income, and shares by what went out', () => {
    const s = splitOf(100_000, 90_000, 30_000)!;
    expect(s.parts[2]).toMatchObject({ name: 'Over income', paise: 20_000 });
    expect(s.over).toBe(true);
    expect(s.base).toBe(120_000);
  });
});

describe('ringParts', () => {
  const line = (label: string, amount: number, count = 1, key: string | null = label) => ({
    key,
    label,
    count,
    amount_paise: amount,
    pending_count: 0,
    pending_paise: 0,
  });

  it('keeps five parts at most, largest first, and groups the rest as Other', () => {
    const parts = ringParts([
      line('A', 100),
      line('B', 700),
      line('C', 300),
      line('D', 200),
      line('E', 600),
      line('F', 50, 2),
      line('G', 25, 3),
    ]);
    expect(parts.map((p) => [p.label, p.amount_paise])).toEqual([
      ['B', 700],
      ['E', 600],
      ['C', 300],
      ['D', 200],
      ['A', 100],
      ['Other (2)', 75],
    ]);
    expect(parts[5]).toMatchObject({ count: 5, group: true });
    expect(parts[5].members?.map((m) => m.label)).toEqual(['F', 'G']);
  });

  it('has no Other when five lines or fewer', () => {
    expect(ringParts([line('A', 2), line('B', 1)]).map((p) => p.label)).toEqual(['A', 'B']);
  });

  it('puts the untagged line in by its amount, like any other', () => {
    expect(ringParts([line('Food', 10), line('Untagged', 40, 1, null)]).map((p) => p.label)).toEqual([
      'Untagged',
      'Food',
    ]);
  });

  it('ignores empty lines', () => {
    expect(ringParts([line('A', 0, 0), line('B', 5)]).map((p) => p.label)).toEqual(['B']);
  });
});

describe('trendWindow', () => {
  it('lists the months of the range', () => {
    const w = trendWindow('2026-01-01', '2026-08-15');
    expect(w.within).toEqual({ from: '2026-01-01', to: '2026-08-15' });
    expect(w.before).toBeNull();
  });

  it('adds the months before a short range, up to six in all, as whole months', () => {
    const w = trendWindow('2026-11-01', '2026-11-04');
    expect(w.within).toEqual({ from: '2026-11-01', to: '2026-11-04' });
    expect(w.before).toEqual({ from: '2026-06-01', to: '2026-10-31' });
  });

  it('counts a range that starts mid-month by the months it touches', () => {
    const w = trendWindow('2026-10-10', '2026-11-04');
    expect(w.before).toEqual({ from: '2026-06-01', to: '2026-09-30' });
  });

  it('crosses a year', () => {
    const w = trendWindow('2026-02-01', '2026-02-28');
    expect(w.before).toEqual({ from: '2025-09-01', to: '2026-01-31' });
  });
});

describe('coverageBars', () => {
  it('shows whole range covered as one bar', () => {
    expect(coverageBars('2026-10-01', '2026-10-10', [])).toEqual({
      covered: [{ left: 0, width: 100 }],
      coveredDays: 10,
      totalDays: 10,
    });
  });

  it('leaves the missing days out of the bar', () => {
    const b = coverageBars('2026-10-01', '2026-10-10', [{ date_from: '2026-10-09', date_to: '2026-10-10' }]);
    expect(b.coveredDays).toBe(8);
    expect(b.covered).toEqual([{ left: 0, width: 80 }]);
  });

  it('splits the bar around a hole', () => {
    const b = coverageBars('2026-10-01', '2026-10-10', [{ date_from: '2026-10-04', date_to: '2026-10-05' }]);
    expect(b.covered).toEqual([
      { left: 0, width: 30 },
      { left: 50, width: 50 },
    ]);
    expect(b.coveredDays).toBe(8);
  });

  it('is empty when no day is covered', () => {
    const b = coverageBars('2026-10-01', '2026-10-10', [{ date_from: '2026-10-01', date_to: '2026-10-10' }]);
    expect(b).toEqual({ covered: [], coveredDays: 0, totalDays: 10 });
  });
});

describe('share', () => {
  it('is a percentage to one decimal, from whole paise', () => {
    expect(share(5_000, 100_000)).toBe('5.0%');
    expect(share(200_000, 1_200_000)).toBe('16.7%');
  });

  it('is a dash when there is nothing to share', () => {
    expect(share(0, 0)).toBe('—');
  });
});

describe('trendMonths', () => {
  const month = (m: string, from: string, to: string, spend = 0, income = 0, invested = 0) => ({
    month: m,
    date_from: from,
    date_to: to,
    spend_paise: spend,
    spend_count: spend ? 1 : 0,
    income_paise: income,
    income_count: income ? 1 : 0,
    invested_paise: invested,
    invested_count: invested ? 1 : 0,
    accounts: [],
  });

  it('marks the months of the range, and the days a month holds when the range cuts it short', () => {
    const rows = trendMonths({
      before: [],
      within: [
        month('2026-08', '2026-08-15', '2026-08-31', 100),
        month('2026-09', '2026-09-01', '2026-09-30', 200, 300, 400),
        month('2026-10', '2026-10-01', '2026-10-04', 50),
      ],
    });
    expect(rows.map((r) => [r.label, r.y, r.inRange, r.part])).toEqual([
      ['Aug', 2026, true, { from: 15, to: 31 }],
      ['Sep', 2026, true, null],
      ['Oct', 2026, true, { from: 1, to: 4 }],
    ]);
    expect(rows[1]).toMatchObject({ spend: 200, income: 300, invested: 400 });
  });

  it('keeps the days each month holds as dates, and its figures by account', () => {
    const accounts = [{ account_id: 1, name: 'Test Savings', spend_paise: 150, income_paise: 0, invested_paise: 0 }];
    const rows = trendMonths({
      before: [],
      within: [{ ...month('2026-10', '2026-10-01', '2026-10-04', 150), accounts }],
    });
    expect(rows[0]).toMatchObject({ from: '2026-10-01', to: '2026-10-04', accounts });
  });

  it('puts the months before first, as whole months outside the range', () => {
    const rows = trendMonths({
      before: [month('2026-09', '2026-09-01', '2026-09-30', 10), month('2026-10', '2026-10-01', '2026-10-31', 20)],
      within: [month('2026-11', '2026-11-01', '2026-11-04', 5)],
    });
    expect(rows.map((r) => [r.label, r.inRange, r.part])).toEqual([
      ['Sep', false, null],
      ['Oct', false, null],
      ['Nov', true, { from: 1, to: 4 }],
    ]);
  });

  it('leaves out the empty months before the first one with anything in it', () => {
    const rows = trendMonths({
      before: [
        month('2026-06', '2026-06-01', '2026-06-30'),
        month('2026-07', '2026-07-01', '2026-07-31'),
        month('2026-08', '2026-08-01', '2026-08-31', 30),
        month('2026-09', '2026-09-01', '2026-09-30'),
      ],
      within: [month('2026-10', '2026-10-01', '2026-10-04')],
    });
    expect(rows.map((r) => r.label)).toEqual(['Aug', 'Sep', 'Oct']);
  });

  it('keeps the months of the range even when they are empty', () => {
    const rows = trendMonths({ before: [month('2026-09', '2026-09-01', '2026-09-30')], within: [month('2026-10', '2026-10-01', '2026-10-04')] });
    expect(rows.map((r) => r.label)).toEqual(['Oct']);
  });
});

describe('waitingSplit (what waits for a decision, taken out of the lines)', () => {
  const line = (key: string, count: number, amount: number, pc = 0, pp = 0) => ({
    key,
    label: key,
    count,
    amount_paise: amount,
    pending_count: pc,
    pending_paise: pp,
  });

  it('takes the suggested transfers out of each line and adds them up apart, so nothing is counted twice', () => {
    const split = waitingSplit([line('A', 3, 3500, 2, 3000), line('B', 1, 500), line('C', 2, 900, 1, 400)]);
    expect(split.lines.map((l) => [l.key, l.count, l.amount_paise])).toEqual([
      ['A', 1, 500],
      ['B', 1, 500],
      ['C', 1, 500],
    ]);
    expect(split.waiting).toEqual({ count: 3, amount_paise: 3400 });
  });

  it('drops a line that is all waiting, and says nothing waits when nothing does', () => {
    const split = waitingSplit([line('A', 2, 3000, 2, 3000), line('B', 1, 500)]);
    expect(split.lines.map((l) => l.key)).toEqual(['B']);
    expect(waitingSplit([line('B', 1, 500)]).waiting).toEqual({ count: 0, amount_paise: 0 });
  });
});

describe('ringParts with a part that waits', () => {
  it('keeps four parts when asked to leave room for the waiting one', () => {
    const lines = ['A', 'B', 'C', 'D', 'E'].map((k, i) => ({
      key: k,
      label: k,
      count: 1,
      amount_paise: 500 - i * 10,
      pending_count: 0,
      pending_paise: 0,
    }));
    const parts = ringParts(lines, 4);
    expect(parts.map((p) => p.label)).toEqual(['A', 'B', 'C', 'D', 'Other (1)']);
  });
});
