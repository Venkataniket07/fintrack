import { ExcludedLine, ReportLine } from '../../models/report';
import { NO_FILTER, UNCATEGORISED, filterParams } from '../../transactions.service';
import { SectionId, excludedLineFilter, sectionLineFilter } from './line-filter';

const FROM = '2026-10-01';
const TO = '2026-10-26';
const line = (key: string | null): ReportLine => ({ key, label: 'Test line', count: 2, amount_paise: 1_000 });
const excluded = (reason: ExcludedLine['reason'], key: string | null): ExcludedLine => ({
  reason,
  key,
  label: 'Test line',
  count: 2,
  debit_paise: 1_000,
  credit_paise: 1_000,
});
const query = (f: Parameters<typeof filterParams>[0]) => filterParams(f, 0).toString();

describe('the rows behind a dashboard line', () => {
  it.each<[SectionId, string]>([
    ['expense', 'debit'],
    ['invested', 'debit'],
    ['redeemed', 'credit'],
    ['income', 'credit'],
  ])('%s is the %s side, in no confirmed transfer, for the period', (id, side) => {
    expect(sectionLineFilter(id, line('groceries'), FROM, TO)).toEqual({
      ...NO_FILTER,
      date_from: FROM,
      date_to: TO,
      category: 'groceries',
      direction: side,
      transfer: 'not_confirmed',
    });
  });

  it('asks the API for a category line with its category, side and not-confirmed filter', () => {
    expect(query(sectionLineFilter('expense', line('groceries'), FROM, TO))).toBe(
      'limit=50&offset=0&date_from=2026-10-01&date_to=2026-10-26&category=groceries&transfer=not_confirmed&direction=debit',
    );
  });

  it('asks for rows with no category on the Uncategorised line', () => {
    const f = sectionLineFilter('income', line(null), FROM, TO);
    expect(f.category).toBe(UNCATEGORISED);
    expect(query(f)).toBe(
      'limit=50&offset=0&date_from=2026-10-01&date_to=2026-10-26&uncategorised=true&transfer=not_confirmed&direction=credit',
    );
  });

  it('asks for the rows of a category marked not spending, on both sides, not in a confirmed transfer', () => {
    const f = excludedLineFilter(excluded('category', 'credit_card_payment'), FROM, TO);
    expect(f.direction).toBe('');
    expect(query(f)).toBe(
      'limit=50&offset=0&date_from=2026-10-01&date_to=2026-10-26&category=credit_card_payment&transfer=not_confirmed',
    );
  });

  it('asks only for confirmed transfers on the confirmed-transfer line, whatever their category', () => {
    const f = excludedLineFilter(excluded('confirmed_transfer', null), FROM, TO);
    expect(query(f)).toBe('limit=50&offset=0&date_from=2026-10-01&date_to=2026-10-26&transfer=confirmed');
  });
});
