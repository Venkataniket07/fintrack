import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { Account } from '../../models/account';
import { Preview } from '../../models/import';
import { account } from '../../testing/account-fixture';
import { commitResult, preview } from '../../testing/import-fixture';
import { CommitChoice, Entry } from './entry';
import { ImportCard } from './import-card';

function entry(over: Partial<Entry> = {}): Entry {
  return {
    id: 1,
    file: new File(['x'], 'test-statement.xlsx'),
    status: 'ready',
    preview: preview(),
    message: '',
    result: null,
    notSaved: null,
    ...over,
  };
}

describe('ImportCard', () => {
  let fixture: ComponentFixture<ImportCard>;
  let unlocked: string[];
  let banks: string[];
  let confirmed: CommitChoice[];
  let dismissed: number;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ImportCard],
      providers: [provideRouter([])],
    }).compileComponents();
    fixture = TestBed.createComponent(ImportCard);
    unlocked = [];
    banks = [];
    confirmed = [];
    dismissed = 0;
    const c = fixture.componentInstance;
    c.unlock.subscribe((p) => unlocked.push(p));
    c.bankChosen.subscribe((b) => banks.push(b));
    c.confirm.subscribe((v) => confirmed.push(v));
    c.dismiss.subscribe(() => dismissed++);
    fixture.componentRef.setInput('accounts', [account({ id: 1, name: 'Test Savings' })] satisfies Account[]);
  });

  const root = () => fixture.nativeElement as HTMLElement;
  const text = () => root().textContent?.replace(/\s+/g, ' ') ?? '';
  const button = (label: string) =>
    [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === label);
  const show = (e: Entry) => {
    fixture.componentRef.setInput('entry', e);
    fixture.detectChanges();
  };
  it('says 1 credit and 1 row, not 1 credits', () => {
    show(entry({ preview: preview({ rows: 1, totals: { ...preview().totals, debit_count: 0, credit_count: 1 } }) }));
    const rows = [...root().querySelectorAll('dt')].find((d) => d.textContent === 'Rows')?.nextElementSibling;
    expect(rows?.textContent?.replace(/\s+/g, ' ').trim()).toBe('1 row (0 debits, 1 credit)');
  });

  const ready = (p: Partial<Preview>, extra: Partial<Entry> = {}) => show(entry({ preview: preview(p), ...extra }));
  const control = (label: string) => {
    const id = [...root().querySelectorAll('label')].find((l) => l.textContent?.trim() === label)?.htmlFor;
    return id ? root().querySelector<HTMLInputElement | HTMLSelectElement>(`#${id}`) : null;
  };
  const radios = () => [...root().querySelectorAll<HTMLInputElement>('input[type="radio"]')];
  const choose = (n: number) => {
    radios()[n].click();
    fixture.detectChanges();
  };

  describe('before there is a preview', () => {
    it('says a waiting file is waiting, and can be removed', () => {
      show(entry({ status: 'waiting', preview: null }));
      expect(text()).toContain('test-statement.xlsx');
      expect(text()).toContain('Waiting');
      button('Remove')!.click();
      expect(dismissed).toBe(1);
    });

    it('says a file is being read', () => {
      show(entry({ status: 'reading', preview: null }));
      expect(root().querySelector('[role="status"]')?.textContent).toContain('Reading');
    });

    it('asks for the password, says it is not stored, and sends it once', () => {
      show(entry({ status: 'password', preview: null }));
      expect(text()).toContain('not stored');
      const pw = control('Password')!;
      expect(pw.getAttribute('type')).toBe('password');
      pw.value = 'secret';
      button('Open file')!.click();
      expect(unlocked).toEqual(['secret']);
      expect(pw.value).toBe('');
    });

    it('does not send an empty password', () => {
      show(entry({ status: 'password', preview: null }));
      button('Open file')!.click();
      expect(unlocked).toEqual([]);
    });

    it('says why a password did not work', () => {
      show(entry({ status: 'password', preview: null, message: 'That password did not work.' }));
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('That password did not work.');
    });

    it('shows why a file failed, in the API words', () => {
      show(entry({ status: 'failed', preview: null, message: 'This file could not be read as a bank statement.' }));
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('could not be read');
      button('Remove')!.click();
      expect(dismissed).toBe(1);
    });
  });

  describe('a matched statement that passed', () => {
    beforeEach(() => ready({}));

    it('shows the bank with how sure the detection is', () => {
      expect(text()).toContain('HDFC');
      expect(text()).toContain('detected');
      expect(text()).toContain('90');
    });

    it('shows period, totals and the balance result', () => {
      expect(text()).toContain('01 Mar 2026 to 31 Mar 2026');
      expect(text()).toContain('12 rows');
      expect(text()).toContain('₹10,000.00');
      expect(text()).toContain('₹25,000.00');
      expect(text()).toContain('₹50,000.00');
      expect(text()).toContain('₹65,000.00');
      expect(text()).toContain('Balance check passed');
    });

    it('shows the matched account and the new and duplicate counts', () => {
      expect(text()).toContain('Test Savings');
      expect(text()).toContain('10 new');
      expect(text()).toContain('2 already in the account');
    });

    it('imports into that account only when asked, with the count the user saw', () => {
      expect(confirmed).toEqual([]);
      button('Import')!.click();
      expect(confirmed).toEqual([
        { account_id: 1, accept_breaks: false, skip_deposit: false, expected_rows_new: 10 },
      ]);
    });

    it('cannot import twice while saving', () => {
      show(entry({ status: 'saving' }));
      expect(button('Import')!.disabled).toBe(true);
    });
  });

  describe('bank', () => {
    it('lists the known banks and reports a change', () => {
      ready({});
      const select = control('Bank') as HTMLSelectElement;
      expect([...select.options].map((o) => o.value)).toEqual(['HDFC', 'Indian Bank', 'SBI']);
      expect(select.value).toBe('HDFC');
      select.value = 'SBI';
      select.dispatchEvent(new Event('change'));
      expect(banks).toEqual(['SBI']);
    });

    it('asks for a bank when none was detected, and offers no import yet', () => {
      ready({ bank: null, bank_confidence: null, account: { status: 'needs_bank', account_id: null, candidates: [], proposal: null }, rows_new: null, rows_duplicate: null });
      expect(text()).toContain('Choose the bank');
      expect((control('Bank') as HTMLSelectElement).value).toBe('');
      expect(button('Import')!.disabled).toBe(true);
      expect(radios().length).toBe(0);
    });

    it('says a bank the user chose was chosen by them', () => {
      ready({ bank: 'SBI', bank_source: 'user', bank_confidence: null });
      expect(text()).toContain('chosen by you');
      expect(text()).not.toContain('detected');
    });
  });

  describe('several possible accounts', () => {
    const many = {
      account: {
        status: 'choose' as const,
        account_id: null,
        candidates: [
          { account_id: 1, name: 'Test Savings', account_no_masked: 'XXXX0001', rows_duplicate: 3 },
          { account_id: 2, name: 'Test Savings Two', account_no_masked: null, rows_duplicate: 0 },
        ],
        proposal: { kind: 'savings' as const, name: 'HDFC savings ending 0001', bank: 'HDFC', account_no_masked: 'XXXX0001', parent_account_id: null },
      },
      rows_new: null,
      rows_duplicate: null,
    };

    beforeEach(() => ready(many));

    it('guesses nothing: no account is chosen and Import is off', () => {
      expect(radios().filter((r) => r.checked)).toEqual([]);
      expect(button('Import')!.disabled).toBe(true);
      expect(radios().length).toBe(3); // two accounts and a new one
    });

    it('shows each account with the rows it already has', () => {
      expect(text()).toContain('Test Savings Two');
      expect(text()).toContain('3 of these rows are already in it');
    });

    it('shows the counts for the account picked and imports into it', () => {
      choose(0);
      expect(text()).toContain('9 new');
      expect(text()).toContain('3 already in the account');
      button('Import')!.click();
      expect(confirmed).toEqual([
        { account_id: 1, accept_breaks: false, skip_deposit: false, expected_rows_new: 9 },
      ]);
    });

    it('chooses the account the user came from when it is one of those offered, and imports into it', () => {
      fixture.componentRef.setInput('preferred', 2);
      fixture.detectChanges();
      expect(radios().map((r) => r.checked)).toEqual([false, true, false]);
      expect(button('Import')!.disabled).toBe(false);
      button('Import')!.click();
      expect(confirmed).toEqual([{ account_id: 2, accept_breaks: false, skip_deposit: false, expected_rows_new: 12 }]);
    });

    it('lets the user pick another account over the one they came from', () => {
      fixture.componentRef.setInput('preferred', 2);
      fixture.detectChanges();
      choose(0);
      expect(radios().map((r) => r.checked)).toEqual([true, false, false]);
    });

    it('guesses nothing when the account the user came from is not one of those offered', () => {
      fixture.componentRef.setInput('preferred', 9);
      fixture.detectChanges();
      expect(radios().filter((r) => r.checked)).toEqual([]);
      expect(button('Import')!.disabled).toBe(true);
    });

    it('can create a new account instead, from the proposal', () => {
      choose(2);
      expect(text()).toContain('HDFC savings ending 0001');
      expect(text()).toContain('12 new');
      button('Import')!.click();
      expect(confirmed).toEqual([
        { new_account: { kind: 'savings', name: 'HDFC savings ending 0001' }, accept_breaks: false, skip_deposit: false, expected_rows_new: 12 },
      ]);
    });
  });

  describe('a statement for a new account', () => {
    const proposed = {
      account: {
        status: 'proposed' as const,
        account_id: null,
        candidates: [],
        proposal: { kind: 'savings' as const, name: 'HDFC savings ending 0001', bank: 'HDFC', account_no_masked: 'XXXX0001', parent_account_id: null },
      },
      rows_new: 12,
      rows_duplicate: 0,
    };

    beforeEach(() => ready(proposed));

    it('proposes the account and says nothing is created until the import', () => {
      expect(text()).toContain('HDFC savings ending 0001');
      expect(text()).toContain('created when you import');
    });

    it('lets the user change the name and type in the account form before importing', () => {
      button('Change')!.click();
      fixture.detectChanges();
      const name = control('Name') as HTMLInputElement;
      expect(name.value).toBe('HDFC savings ending 0001');
      name.value = 'Test Joint Account';
      name.dispatchEvent(new Event('input'));
      const type = control('Type') as HTMLSelectElement;
      expect([...type.options].map((o) => o.value)).toEqual(['savings', 'current', 'credit_card']);
      type.value = 'current';
      type.dispatchEvent(new Event('change'));
      root().querySelector('form')!.dispatchEvent(new Event('submit', { cancelable: true }));
      fixture.detectChanges();
      expect(root().querySelector('form')).toBeNull();
      expect(text()).toContain('Test Joint Account');
      button('Import')!.click();
      expect(confirmed[0].new_account).toEqual({ kind: 'current', name: 'Test Joint Account' });
    });

    it('keeps the proposal when the form is cancelled', () => {
      button('Change')!.click();
      fixture.detectChanges();
      button('Cancel')!.click();
      fixture.detectChanges();
      expect(root().querySelector('form')).toBeNull();
      button('Import')!.click();
      expect(confirmed[0].new_account?.name).toBe('HDFC savings ending 0001');
    });
  });

  describe('a failed balance check', () => {
    const failed = {
      balance: {
        status: 'fail' as const,
        breaks: [
          { row: 4, txn_date: '2026-03-05', debit_paise: 12_345, credit_paise: 0, balance_paise: 987_600 },
          { row: 9, txn_date: '2026-03-12', debit_paise: 0, credit_paise: 50_000, balance_paise: null },
        ],
        footer: [
          { name: 'footer debits', ok: false, expected: 1_100_000, got: 1_000_000 },
          { name: 'footer dr count', ok: true, expected: 8, got: 8 },
        ],
        unreadable: ['row 11: date missing'],
        problem_count: 4,
      },
    };

    beforeEach(() => ready(failed));

    it('says the check failed and how many problems there are', () => {
      expect(text()).toContain('Balance check failed');
      expect(text()).toContain('4 problems');
    });

    it('lists the rows that break, with debit, credit and balance in their own columns', () => {
      const rows = [...root().querySelectorAll('table.breaks tbody tr')].map((r) => r.textContent?.replace(/\s+/g, ' ').trim());
      expect(rows.length).toBe(2);
      expect(rows[0]).toContain('4');
      expect(rows[0]).toContain('05 Mar 2026');
      expect(rows[0]).toContain('₹123.45');
      expect(rows[0]).toContain('₹9,876.00');
      expect(rows[1]).toContain('₹500.00');
      const heads = [...root().querySelectorAll('table.breaks thead th')].map((h) => h.textContent?.trim());
      expect(heads).toEqual(['Row', 'Date', 'Debit', 'Credit', 'Balance']);
    });

    it('shows each footer figure against what was parsed, counts as counts', () => {
      expect(text()).toContain('footer debits');
      expect(text()).toContain('statement ₹11,000.00, parsed ₹10,000.00');
      expect(text()).toContain('mismatch');
      expect(text()).toContain('statement 8, parsed 8');
      expect(text()).toContain('matches');
    });

    it('lists rows that could not be read', () => {
      expect(text()).toContain('row 11: date missing');
    });

    it('has no plain Import, only an explicit Import anyway that names the check', () => {
      choose(0);
      expect(button('Import')).toBeUndefined();
      expect(text()).toContain('imported with breaks');
      button('Import anyway')!.click();
      expect(confirmed).toEqual([
        { account_id: 1, accept_breaks: true, skip_deposit: false, expected_rows_new: 10 },
      ]);
    });

    it('does not send anything until Import anyway is pressed', () => {
      expect(confirmed).toEqual([]);
    });
  });

  it('says when the balance check could not run', () => {
    ready({ balance: { status: 'not_run', breaks: [], footer: [], unreadable: [], problem_count: 0 } });
    expect(text()).toContain('Balance check not run');
    expect(text()).toContain('no balance');
    expect(button('Import')).toBeDefined();
  });

  it('shows only the first breaks and the rest on request', () => {
    const breaks = Array.from({ length: 25 }, (_, i) => ({
      row: i + 1,
      txn_date: '2026-03-05',
      debit_paise: 100,
      credit_paise: 0,
      balance_paise: 100,
    }));
    ready({ balance: { status: 'fail', breaks, footer: [], unreadable: [], problem_count: 25 } });
    expect(root().querySelectorAll('table.breaks tbody tr').length).toBe(10);
    button('Show all 25')!.click();
    fixture.detectChanges();
    expect(root().querySelectorAll('table.breaks tbody tr').length).toBe(25);
  });

  describe('the balance check comes first', () => {
    it.each([
      ['pass', 'Balance check passed'],
      ['fail', 'Balance check failed'],
      ['not_run', 'Balance check not run'],
    ] as const)('for a %s result, right under the file name', (status, words) => {
      ready({ layout_changed: 'HDFC', balance: { status, breaks: [], footer: [], unreadable: [], problem_count: 0 } });
      const second = root().querySelector('article h3')!.nextElementSibling!;
      expect(second.getAttribute('aria-label')).toBe('Balance check');
      expect(second.getAttribute('data-status')).toBe(status);
      expect(second.textContent).toContain(words);
    });

    it('lists opening, debits, credits and closing before the period and rows', () => {
      ready({});
      const terms = [...root().querySelectorAll('.facts dt')].map((d) => d.textContent?.trim());
      expect(terms.slice(-2)).toEqual(['Period', 'Rows']);
      expect(terms.indexOf('Opening balance')).toBeLessThan(terms.indexOf('Debits'));
    });
  });

  describe('a bank whose layout has changed', () => {
    it('says which bank and asks for a check of the rows', () => {
      ready({ layout_changed: 'HDFC' });
      const note = root().querySelector('.layout-warning');
      expect(note?.getAttribute('role')).toBe('status');
      expect(note?.textContent?.replace(/\s+/g, ' ').trim()).toBe(
        "This looks like an HDFC statement, but its columns don't match the HDFC layout. Check the rows before importing.",
      );
      expect(note?.tagName).toBe('APP-CALLOUT');
    });

    it('shows nothing for a file a profile read', () => {
      ready({ layout_changed: null });
      expect(root().querySelector('.layout-warning')).toBeNull();
    });

    it('does not stop the import', () => {
      ready({ layout_changed: 'HDFC' });
      expect(button('Import')!.disabled).toBe(false);
    });

    it('can show together with the already-imported note', () => {
      ready({ layout_changed: 'SBI', already_imported: { id: 3, account_id: 1, created_at: '2026-10-20T08:15:00Z' } });
      expect(root().querySelectorAll('app-callout[data-tone="warn"]').length).toBe(2);
    });
  });

  describe('a file already imported', () => {
    const again = { already_imported: { id: 3, account_id: 1, created_at: '2026-10-20T08:15:00Z' } };

    it('says so and when', () => {
      ready(again);
      expect(root().querySelector('[role="status"]')?.textContent).toContain('already imported on 20 Oct 2026');
    });

    it('offers nothing to import when no row would be new', () => {
      ready({ ...again, rows_new: 0, rows_duplicate: 12 });
      expect(button('Import')!.disabled).toBe(true);
      expect(text()).toContain('Nothing new');
    });
  });

  describe('SBI MOD deposit', () => {
    const mod = (over: object) => ({
      deposit: { account_id: null, proposal: { kind: 'deposit' as const, name: 'SBI MOD deposit', bank: 'SBI', account_no_masked: null, parent_account_id: 1 }, balance_paise: 32_000_000, balance_date: '2026-10-21', ambiguous: false, ...over },
    });

    it('offers to record the printed balance on a new deposit, on by default', () => {
      ready(mod({}));
      expect(text()).toContain('₹3,20,000.00');
      expect(text()).toContain('as of 21 Oct 2026');
      expect(text()).toContain('SBI MOD deposit');
      const box = control('Record the MOD balance') as HTMLInputElement;
      expect(box.checked).toBe(true);
      button('Import')!.click();
      expect(confirmed[0].skip_deposit).toBe(false);
    });

    it('skips the deposit when unticked', () => {
      ready(mod({}));
      const box = control('Record the MOD balance') as HTMLInputElement;
      box.click();
      fixture.detectChanges();
      button('Import')!.click();
      expect(confirmed[0].skip_deposit).toBe(true);
    });

    it('names an existing deposit it will update', () => {
      ready(mod({ account_id: 7, proposal: null }));
      show(entry({ preview: preview(mod({ account_id: 7, proposal: null })) }));
      expect(text()).toContain('existing deposit');
    });

    it('does not guess when there are several deposits', () => {
      ready(mod({ ambiguous: true, proposal: null }));
      expect(control('Record the MOD balance')).toBeNull();
      expect(text()).toContain('several deposits');
    });

    it('shows nothing about deposits for other statements', () => {
      ready({});
      expect(text()).not.toContain('MOD');
    });
  });

  describe('after the import', () => {
    const done = (r: Partial<ReturnType<typeof commitResult>>) =>
      show(entry({ status: 'done', result: commitResult(r) }));

    it('says how many rows were added and where, in words', () => {
      done({});
      expect(text()).toContain('Imported');
      expect(text()).toContain('10 new rows');
      expect(text()).toContain('2 duplicates skipped');
      expect(text()).toContain('Test Savings');
    });

    it('says a new account was created', () => {
      done({ account_created: true });
      expect(text()).toContain('account was created');
    });

    it('says when the import was kept with breaks', () => {
      done({ breaks_accepted: true, balance_check: 'fail' });
      expect(text()).toContain('imported with breaks');
    });

    it('says the count changed since the preview', () => {
      done({ counts_changed: true, rows_new: 7 });
      expect(root().querySelector('[role="status"]')?.textContent).toContain('changed since the preview');
      expect(text()).toContain('7 new rows');
    });

    it('points to Accounts when a holder name is waiting for a yes or no', () => {
      done({ holder_name_suggested: true });
      expect(root().querySelector('a')?.getAttribute('href')).toBe('/accounts');
    });

    it('says a deposit balance was recorded', () => {
      done({ deposit_account_id: 7, deposit_created: true });
      expect(text()).toContain('MOD deposit');
    });

    it('can be dismissed', () => {
      done({});
      button('Dismiss')!.click();
      expect(dismissed).toBe(1);
    });
  });

  it('shows why a refused import was refused and lets the user try again', () => {
    show(entry({ message: 'That account is at SBI, this statement is from HDFC.' }));
    expect(root().querySelector('[role="alert"]')?.textContent).toContain('That account is at SBI');
    expect(button('Import')!.disabled).toBe(false);
  });
});
