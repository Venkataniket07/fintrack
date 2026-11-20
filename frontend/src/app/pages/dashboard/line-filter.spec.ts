import { ExcludedLine } from '../../models/report';
import { filterParams } from '../../transactions.service';
import { excludedLineFilter } from './line-filter';

const FROM = '2026-10-01';
const TO = '2026-10-26';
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
  it('asks for the rows of a category marked not spending, on both sides, not in a confirmed transfer', () => {
    const f = excludedLineFilter(excluded('category', 'credit_card_payment'), FROM, TO);
    expect(f.direction).toBe('');
    expect(query(f)).toBe(
      'limit=50&offset=0&date_from=2026-10-01&date_to=2026-10-26&category=credit_card_payment&transfer=not_confirmed',
    );
  });

  it('asks for the rows of a category no longer in the file by its key, not in a confirmed transfer', () => {
    const f = excludedLineFilter(excluded('unknown_category', 'old_cash'), FROM, TO);
    expect(query(f)).toBe(
      'limit=50&offset=0&date_from=2026-10-01&date_to=2026-10-26&category=old_cash&transfer=not_confirmed',
    );
  });

  it('asks only for confirmed transfers on the confirmed-transfer line, whatever their category', () => {
    const f = excludedLineFilter(excluded('confirmed_transfer', null), FROM, TO);
    expect(query(f)).toBe('limit=50&offset=0&date_from=2026-10-01&date_to=2026-10-26&transfer=confirmed');
  });
});
