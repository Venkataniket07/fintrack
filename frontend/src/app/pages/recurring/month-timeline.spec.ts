import { Occurrence, Series } from '../../models/recurring';
import { series } from '../../testing/series-fixture';
import { monthFigures, monthItems, monthName } from './month-timeline';

const TODAY = '2026-10-27';
const at = (...pairs: [string, Occurrence['state']][]): Occurrence[] => pairs.map(([date, state]) => ({ date, state }));

const rent = () =>
  series({
    id: 1,
    party_name: 'Test Landlord',
    status: 'confirmed',
    expected_amount_paise: 1_400_000,
    expected: at(['2026-10-05', 'paid'], ['2026-11-05', 'upcoming']),
  });
const gym = () =>
  series({
    id: 2,
    party_name: 'Test Gym',
    status: 'confirmed',
    expected_amount_paise: 150_000,
    expected: at(['2026-09-15', 'paid'], ['2026-10-15', 'missed'], ['2026-11-15', 'upcoming']),
  });
const phone = () =>
  series({
    id: 3,
    party_name: 'Test Phone',
    status: 'confirmed',
    expected_amount_paise: 59_900,
    account_name: 'Test Account Two',
    expected: at(['2026-09-12', 'paid'], ['2026-10-12', 'no_statement'], ['2026-11-12', 'upcoming']),
  });
const wages = () =>
  series({
    id: 4,
    party_name: 'Test Employer',
    direction: 'credit',
    status: 'confirmed',
    expected_amount_paise: 9_200_000,
    expected: at(['2026-10-01', 'paid'], ['2026-11-01', 'upcoming']),
  });

describe('this month on the Recurring page', () => {
  it('takes the dates of the current month from the confirmed series, by date and then name', () => {
    const items = monthItems([rent(), gym(), phone(), wages()], TODAY);
    expect(items.map((i) => [i.date, i.name, i.state])).toEqual([
      ['2026-10-01', 'Test Employer', 'paid'],
      ['2026-10-05', 'Test Landlord', 'paid'],
      ['2026-10-12', 'Test Phone', 'no_statement'],
      ['2026-10-15', 'Test Gym', 'missed'],
    ]);
  });

  it('leaves out suggested and dismissed series, and dates in other months', () => {
    const suggested: Series = { ...rent(), id: 9, status: 'suggested' };
    const dismissed: Series = { ...rent(), id: 8, status: 'dismissed', expected: [] };
    expect(monthItems([suggested, dismissed], TODAY)).toEqual([]);
    expect(monthItems([rent()], '2026-12-10')).toEqual([]);
  });

  it('carries what the row needs: amount, account, direction and series', () => {
    const [item] = monthItems([phone()], TODAY);
    expect(item).toMatchObject({
      seriesId: 3,
      amount_paise: 59_900,
      account: 'Test Account Two',
      direction: 'debit',
    });
  });

  it('names the month from the date text, with no time zone in the way', () => {
    expect(monthName('2026-10-27')).toBe('October');
    expect(monthName('2026-01-01')).toBe('January');
    expect(monthName('2026-12-31')).toBe('December');
  });

  describe('the figures', () => {
    const figures = () => monthFigures(monthItems([rent(), gym(), phone(), wages()], TODAY));

    it('count and add up only what goes out, state by state', () => {
      const f = figures();
      expect(f.out).toEqual({ count: 3, paise: 1_400_000 + 150_000 + 59_900 });
      expect(f.byState.paid).toEqual({ count: 1, paise: 1_400_000 });
      expect(f.byState.missed).toEqual({ count: 1, paise: 150_000 });
      expect(f.byState.no_statement).toEqual({ count: 1, paise: 59_900 });
      expect(f.byState.due).toEqual({ count: 0, paise: 0 });
      expect(f.byState.upcoming).toEqual({ count: 0, paise: 0 });
    });

    it('say when money in was left out', () => {
      expect(figures().incomeLeftOut).toBe(true);
      expect(monthFigures(monthItems([rent()], TODAY)).incomeLeftOut).toBe(false);
    });

    it('are zero when nothing is expected this month', () => {
      const f = monthFigures([]);
      expect(f.out).toEqual({ count: 0, paise: 0 });
      expect(f.incomeLeftOut).toBe(false);
    });
  });
});
