import { CommitResult } from '../../models/import';
import { Result } from '../../shared/result-dialog';

// One statement that was imported: what it was called, where it went and the days it covers.
export interface Imported {
  file: string;
  account: string;
  from: string;
  to: string;
  result: CommitResult;
}

export const STEPS_UNFINISHED =
  'Some steps after the import did not finish (payees and suggestions may be missing). They run again the next time FinTrack starts.';
const STEPS_RUNNING =
  'Payees and suggestions are still being worked out and will show up in a moment.';

// What to say about the steps after the import, when there is something to say.
function stepsSentence(results: CommitResult[]): string | null {
  if (results.some((r) => r.steps === 'failed')) return STEPS_UNFINISHED;
  return results.some((r) => r.steps === 'running') ? STEPS_RUNNING : null;
}

export const IMPORT_STEPS = ['Choose', 'Check', 'Confirm'];
const CONFIRM = { names: IMPORT_STEPS, current: 2 };

const rows = (n: number) => `${n} new ${n === 1 ? 'row' : 'rows'}`;

function balanceSentence(r: CommitResult): string {
  if (r.balance_check === 'pass') return 'The balance check passed.';
  if (r.breaks_accepted)
    return 'The balance check failed and the rows were kept, marked as imported with breaks.';
  return 'The statement has no balance column, so its balance could not be checked.';
}

// The popup after an import, in words: what was added, whether the balance check passed, and what is left to look at.
// `review` is how many rows in the statements' days still need a look.
export function importSummary(list: Imported[], review: number): Result {
  const from = list.map((d) => d.from).sort()[0];
  const to = list
    .map((d) => d.to)
    .sort()
    .reverse()[0];
  const look =
    review > 0 ? `${review} ${review === 1 ? 'row needs' : 'rows need'} a look under Review.` : '';
  const goTo = {
    label: 'Open Transactions',
    path: `/transactions?from=${from}&to=${to}${review > 0 ? '&kind=review' : ''}`,
  };
  if (list.length === 1) {
    const [d] = list;
    const r = d.result;
    const parts = [
      r.rows_new === 0
        ? `No new rows were added to ${d.account}.`
        : `${rows(r.rows_new)} ${r.rows_new === 1 ? 'was' : 'were'} added to ${d.account}.`,
    ];
    if (r.rows_duplicate > 0) {
      parts.push(
        `${r.rows_duplicate} ${r.rows_duplicate === 1 ? 'row was' : 'rows were'} already there and ${r.rows_duplicate === 1 ? 'was' : 'were'} skipped.`,
      );
    }
    if (r.counts_changed) parts.push('The count changed since you looked at it.');
    parts.push(balanceSentence(r));
    const steps = stepsSentence([r]);
    if (steps) parts.push(steps);
    if (look) parts.push(look);
    const undo = { label: 'Undo import', path: `/imports/history?undo=${r.import_id}` };
    return { found: true, title: 'Statement imported', body: parts.join(' '), goTo, undo, steps: CONFIRM };
  }
  const added = list.reduce((n, d) => n + d.result.rows_new, 0);
  const names = [...new Set(list.map((d) => d.account))];
  const joined =
    names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}` : names[0];
  const unchecked = list.filter((d) => d.result.balance_check !== 'pass').length;
  const parts = [`${list.length} statements were imported: ${rows(added)} in ${joined}.`];
  parts.push(
    unchecked === 0
      ? 'Every balance check passed.'
      : `${unchecked} of them did not pass the balance check.`,
  );
  const steps = stepsSentence(list.map((d) => d.result));
  if (steps) parts.push(steps);
  if (look) parts.push(look);
  const undo = { label: 'Undo in Import history', path: '/imports/history' };
  return { found: true, title: 'Statements imported', body: parts.join(' '), goTo, undo, steps: CONFIRM };
}
