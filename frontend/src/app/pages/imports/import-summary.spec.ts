import { commitResult } from '../../testing/import-fixture';
import { Imported, importSummary } from './import-summary';

const done = (over: Partial<Imported> = {}): Imported => ({
  file: 'test-statement.xlsx',
  account: 'Test Savings',
  from: '2026-03-01',
  to: '2026-03-31',
  result: commitResult(),
  ...over,
});

describe('importSummary (what the popup says after statements are imported)', () => {
  it('says how many rows were added to which account, and that the check passed', () => {
    const r = importSummary([done()], 0);
    expect(r.found).toBe(true);
    expect(r.title).toBe('Statement imported');
    expect(r.body).toBe(
      '10 new rows were added to Test Savings. 2 rows were already there and were skipped. The balance check passed.',
    );
  });

  it('says one row in the singular, and leaves out the skipped rows when there are none', () => {
    const r = importSummary(
      [done({ result: commitResult({ rows_new: 1, rows_duplicate: 0 }) })],
      0,
    );
    expect(r.body).toBe('1 new row was added to Test Savings. The balance check passed.');
  });

  it('says how many rows need a look under Review, and opens Transactions on them', () => {
    const r = importSummary([done()], 3);
    expect(r.body).toContain('3 rows need a look under Review.');
    expect(r.goTo).toEqual({
      label: 'Open Transactions',
      path: '/transactions?from=2026-03-01&to=2026-03-31&kind=review',
    });
    expect(importSummary([done()], 1).body).toContain('1 row needs a look under Review.');
  });

  it('opens the rows of the statement when none need a look', () => {
    expect(importSummary([done()], 0).goTo).toEqual({
      label: 'Open Transactions',
      path: '/transactions?from=2026-03-01&to=2026-03-31',
    });
  });

  it('says so when the statement has no balance to check, and when the rows were kept with breaks', () => {
    expect(
      importSummary([done({ result: commitResult({ balance_check: 'not_run' }) })], 0).body,
    ).toContain('The statement has no balance column, so its balance could not be checked.');
    const kept = importSummary(
      [done({ result: commitResult({ balance_check: 'fail', breaks_accepted: true }) })],
      0,
    );
    expect(kept.body).toContain(
      'The balance check failed and the rows were kept, marked as imported with breaks.',
    );
  });

  it('says the new rows changed since the preview', () => {
    const r = importSummary(
      [done({ result: commitResult({ counts_changed: true, rows_new: 9 }) })],
      0,
    );
    expect(r.body).toContain('The count changed since you looked at it.');
  });

  it('adds up several statements, over the range they cover together', () => {
    const r = importSummary(
      [
        done(),
        done({
          file: 'b.xlsx',
          account: 'Test Current',
          from: '2026-02-01',
          to: '2026-02-28',
          result: commitResult({ rows_new: 5, rows_duplicate: 0 }),
        }),
      ],
      2,
    );
    expect(r.title).toBe('Statements imported');
    expect(r.body).toBe(
      '2 statements were imported: 15 new rows in Test Savings and Test Current. Every balance check passed. 2 rows need a look under Review.',
    );
    expect(r.goTo?.path).toBe('/transactions?from=2026-02-01&to=2026-03-31&kind=review');
  });

  it('says the payees and suggestions are still being worked out while the steps run', () => {
    const r = importSummary([done({ result: commitResult({ steps: 'running' }) })], 0);
    expect(r.body).toContain(
      'Payees and suggestions are still being worked out and will show up in a moment.',
    );
    expect(r.body).not.toContain('did not finish');
  });

  it('says it once for several statements when any of them still has steps running', () => {
    const r = importSummary([done(), done({ result: commitResult({ steps: 'running' }) })], 0);
    expect(r.body.match(/still being worked out/g)).toHaveLength(1);
  });

  it('says so when a step after the import did not finish, and that it runs again', () => {
    const r = importSummary([done({ result: commitResult({ steps: 'failed' }) })], 0);
    expect(r.body).toContain(
      'Some steps after the import did not finish (payees and suggestions may be missing). They run again the next time FinTrack starts.',
    );
  });

  it('says nothing about the steps when they all finished', () => {
    const body = importSummary([done()], 0).body;
    expect(body).not.toContain('did not finish');
    expect(body).not.toContain('still being worked out');
  });

  it('says it once for several statements when any of them had a step that did not finish', () => {
    const r = importSummary([done(), done({ result: commitResult({ steps: 'failed' }) })], 0);
    expect(r.body.match(/did not finish/g)).toHaveLength(1);
  });

  it('counts the statements whose balance check did not pass', () => {
    const r = importSummary(
      [done(), done({ result: commitResult({ balance_check: 'not_run' }) })],
      0,
    );
    expect(r.body).toContain('1 of them did not pass the balance check.');
  });
});

describe('importSummary: undo and the step it is on', () => {
  it('offers to undo the one import, on the history page', () => {
    const r = importSummary([done({ result: commitResult({ import_id: 7 }) })], 0);
    expect(r.undo).toEqual({ label: 'Undo import', path: '/imports/history?undo=7' });
    expect(r.steps).toEqual({ names: ['Choose', 'Check', 'Confirm'], current: 2 });
  });

  it('sends several imports to the history, where each is undone', () => {
    const r = importSummary([done(), done()], 0);
    expect(r.undo).toEqual({ label: 'Undo in Import history', path: '/imports/history' });
  });
});
