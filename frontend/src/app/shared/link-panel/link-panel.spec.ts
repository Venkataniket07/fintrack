import { readFileSync } from 'node:fs';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { AccountsService } from '../../accounts.service';
import { Account } from '../../models/account';
import { Transaction } from '../../models/transaction';
import { account } from '../../testing/account-fixture';
import { txn } from '../../testing/transaction-fixture';
import { link } from '../../testing/transfer-fixture';
import { LinkPanel, LinkedEvent } from './link-panel';

describe('LinkPanel', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<LinkPanel>;
  let linked: LinkedEvent[];
  let closed: number;
  let stale: number;

  const deposit = account({ id: 3, kind: 'deposit', bank: 'SBI', name: 'Test Deposit' });
  const current = account({ id: 2, name: 'Test Current', kind: 'current' });

  function create(accounts: Account[] = [account(), deposit, current], row: Transaction = txn({ id: 1, account_id: 1 })) {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    http = TestBed.inject(HttpTestingController);
    TestBed.inject(AccountsService).accounts.set(accounts);
    fixture = TestBed.createComponent(LinkPanel);
    fixture.componentRef.setInput('row', row);
    linked = [];
    closed = 0;
    stale = 0;
    fixture.componentInstance.linked.subscribe((e) => linked.push(e));
    fixture.componentInstance.closed.subscribe(() => closed++);
    fixture.componentInstance.stale.subscribe(() => stale++);
    fixture.detectChanges();
  }

  afterEach(() => http.verify());

  const root = () => fixture.nativeElement as HTMLElement;
  const button = (label: string) => [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === label);
  const picker = () => root().querySelector<HTMLSelectElement>('#link-account')!;
  const alert = () => root().querySelector('[role="alert"]')?.textContent ?? '';
  const mode = (value: 'account' | 'row') => root().querySelector<HTMLInputElement>(`input[name="link-mode"][value="${value}"]`)!;
  const radios = () => [...root().querySelectorAll<HTMLInputElement>('input[name="link-row"]')];
  const CANDIDATES = '/api/transactions/1/link-candidates';
  const confirmed = () => link({ id: 7, status: 'confirmed', source: 'manual', score: null, reasons: [] });
  const mate = (over: Partial<Transaction> = {}) =>
    txn({ id: 20, account_id: 2, direction: 'credit', amount_paise: 12_345, txn_date: '2026-03-06', narration: 'IMPS-TEST CREDIT ROW', ...over });

  function pick(value: string) {
    picker().value = value;
    picker().dispatchEvent(new Event('change'));
    fixture.detectChanges();
  }

  describe('an account of mine', () => {
    it('lists the other accounts, not the row’s own, and sends nothing yet', () => {
      create();
      const options = [...picker().querySelectorAll('option')].map((o) => o.textContent?.trim());
      expect(options).toEqual(['Choose an account', 'Test Deposit', 'Test Current']);
      expect(root().textContent).toContain('Nothing is linked until you choose Link');
      http.expectNone('/api/transfers');
    });

    it('says which way the money went for a debit and for a credit', () => {
      create();
      expect(root().textContent).toContain('this debit as money moved to that account');
      fixture.destroy();
      TestBed.resetTestingModule();
      create([account(), deposit], txn({ id: 1, direction: 'credit' }));
      expect(root().textContent).toContain('this credit as money moved from that account');
    });

    it('cannot link until an account is chosen', () => {
      create();
      expect(button('Link')!.disabled).toBe(true);
      button('Link')!.click();
      http.expectNone('/api/transfers');
    });

    it('links the row to the chosen account and says what it made', () => {
      create();
      pick('3');
      button('Link')!.click();
      const req = http.expectOne('/api/transfers');
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual({ transaction_id: 1, account_id: 3 });
      req.flush(confirmed(), { status: 201, statusText: 'Created' });
      expect(linked).toEqual([{ linkId: 7, other: null, accountId: 3 }]);
    });

    it('keeps the choice and shows a plain reason for a failure', () => {
      create();
      pick('3');
      button('Link')!.click();
      http.expectOne('/api/transfers').flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(alert()).toContain('did not work');
      expect(picker().value).toBe('3');
      expect(button('Link')!.disabled).toBe(false);
      expect(linked).toEqual([]);
      expect(stale).toBe(0);
    });

    it('shows the API’s reason and asks for the rows to be reloaded when the row is already linked', () => {
      create();
      pick('3');
      button('Link')!.click();
      http
        .expectOne('/api/transfers')
        .flush(
          { detail: { code: 'already_linked', message: 'That row already has a suggested transfer. Confirm or reject it first.' } },
          { status: 409, statusText: 'Conflict' },
        );
      fixture.detectChanges();
      expect(alert()).toContain('already has a suggested transfer');
      expect(stale).toBe(1);
      expect(linked).toEqual([]);
    });

    it('does not send twice while a request is out', () => {
      create();
      pick('3');
      const send = button('Link')!;
      send.click();
      fixture.detectChanges();
      expect(send.disabled).toBe(true);
      send.click();
      http.expectOne('/api/transfers').flush(confirmed());
    });

    it('closes on Cancel without sending anything', () => {
      create();
      pick('3');
      button('Cancel')!.click();
      expect(closed).toBe(1);
      http.expectNone('/api/transfers');
    });

    it('creates a new account with the account form and selects it, but does not link', () => {
      create();
      button('Add an account')!.click();
      fixture.detectChanges();
      const typeSelect = root().querySelector<HTMLSelectElement>('#' + [...root().querySelectorAll('label')].find((l) => l.textContent?.trim() === 'Type')!.getAttribute('for'))!;
      typeSelect.value = 'cash';
      typeSelect.dispatchEvent(new Event('change'));
      const nameField = root().querySelector<HTMLInputElement>('#' + [...root().querySelectorAll('label')].find((l) => l.textContent?.trim() === 'Name')!.getAttribute('for'))!;
      nameField.value = 'Test Cash';
      nameField.dispatchEvent(new Event('input'));
      fixture.detectChanges();
      root().querySelector('form')!.dispatchEvent(new Event('submit', { cancelable: true }));
      const req = http.expectOne('/api/accounts');
      expect(req.request.body).toEqual({
        kind: 'cash',
        name: 'Test Cash',
        bank: null,
        account_no_masked: null,
        parent_account_id: null,
      });
      req.flush(account({ id: 4, kind: 'cash', bank: null, name: 'Test Cash' }));
      fixture.detectChanges();
      expect(root().querySelector('form')).toBeNull();
      expect(picker().value).toBe('4');
      http.expectNone('/api/transfers'); // choosing it is not linking to it
      expect(linked).toEqual([]);
    });

    it('shows the reason when the account cannot be created, and keeps the form open', () => {
      create();
      button('Add an account')!.click();
      fixture.detectChanges();
      const nameField = root().querySelector<HTMLInputElement>('#' + [...root().querySelectorAll('label')].find((l) => l.textContent?.trim() === 'Name')!.getAttribute('for'))!;
      nameField.value = 'Test Cash';
      nameField.dispatchEvent(new Event('input'));
      root().querySelector('form')!.dispatchEvent(new Event('submit', { cancelable: true }));
      http.expectOne('/api/accounts').flush({ detail: 'That name is already used.' }, { status: 409, statusText: 'Conflict' });
      fixture.detectChanges();
      expect(root().querySelector('form [role="alert"]')?.textContent).toContain('That name is already used.');
    });
  });

  describe('the matching row in another account', () => {
    function openRows() {
      create();
      mode('row').click();
      fixture.detectChanges();
    }

    function answer(items: Transaction[], count = items.length) {
      http.expectOne(CANDIDATES).flush({ count, items });
      fixture.detectChanges();
    }

    function pickRow(id: number) {
      radios().find((x) => x.value === String(id))!.click();
      fixture.detectChanges();
    }

    it('offers an account or a row, with the account chosen first, and asks for nothing yet', () => {
      create();
      expect(mode('account').checked).toBe(true);
      expect(mode('row').checked).toBe(false);
      http.expectNone(CANDIDATES);
    });

    it('asks for the rows that fit when the row choice is made, and links nothing', () => {
      openRows();
      answer([mate()]);
      expect(mode('row').checked).toBe(true);
      expect(root().querySelector('#link-account')).toBeNull();
      http.expectNone('/api/transfers');
    });

    it('says it is looking while the rows are out', () => {
      openRows();
      expect(root().querySelector('[role="status"]')?.textContent).toContain('Looking for the rows that fit');
      answer([]);
    });

    it('lists each candidate with its date, account, narration and signed amount, none chosen', () => {
      openRows();
      answer([mate(), mate({ id: 21, txn_date: '2026-04-20', narration: 'IMPS-TEST CREDIT TWO' })]);
      const items = [...root().querySelectorAll('ul.candidates li')].map((li) => li.textContent?.replace(/\s+/g, ' ').trim());
      expect(items.length).toBe(2);
      expect(items[0]).toContain('06 Mar 2026');
      expect(items[0]).toContain('Test Current');
      expect(items[0]).toContain('IMPS-TEST CREDIT ROW');
      expect(items[0]).toContain('+₹123.45');
      expect(items[0]).toContain('Cr');
      expect(radios().some((r) => r.checked)).toBe(false);
      expect(button('Link')!.disabled).toBe(true);
    });

    it('puts the narration on a line of its own, under the date, account and amount, as the similar rows do', () => {
      openRows();
      answer([mate({ narration: 'IMPS-TEST LONG NARRATION OF A CREDIT ROW' })]);
      const text = root().querySelector('ul.candidates li')!.textContent!.replace(/\s+/g, ' ');
      expect(text.indexOf('06 Mar 2026')).toBeLessThan(text.indexOf('+₹123.45'));
      expect(text.indexOf('+₹123.45')).toBeLessThan(text.indexOf('IMPS-TEST LONG NARRATION'));
      const css = readFileSync(`${process.cwd()}/src/app/shared/link-panel/link-panel.scss`, 'utf8');
      expect(css).toMatch(/'check when amt'\s*'\. what what'/);
      expect(css).not.toContain('110px');
    });

    it('says when only the nearest are shown out of how many fit', () => {
      openRows();
      answer([mate()], 60);
      expect(root().textContent).toContain('Showing the 1 nearest in date of 60');
    });

    it('says what to do when no row fits', () => {
      openRows();
      answer([]);
      expect(root().textContent).toContain('No row in another account has the same amount on the other side');
      expect(radios().length).toBe(0);
      expect(button('Link')!.disabled).toBe(true);
    });

    it('shows a plain error with a retry when the candidates cannot be loaded', () => {
      openRows();
      http.expectOne(CANDIDATES).flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(alert()).toContain('Could not load');
      button('Retry')!.click();
      answer([mate()]);
      expect(radios().length).toBe(1);
    });

    it('links the two rows and says which rows', () => {
      openRows();
      answer([mate()]);
      pickRow(20);
      button('Link')!.click();
      const req = http.expectOne('/api/transfers');
      expect(req.request.body).toEqual({ transaction_id: 1, other_transaction_id: 20 });
      req.flush(confirmed(), { status: 201, statusText: 'Created' });
      expect(linked.length).toBe(1);
      expect(linked[0].linkId).toBe(7);
      expect(linked[0].other?.id).toBe(20);
      expect(linked[0].accountId).toBeNull();
    });

    it('keeps the panel, shows the reason and asks again when a row was linked meanwhile', () => {
      openRows();
      answer([mate()]);
      pickRow(20);
      button('Link')!.click();
      http
        .expectOne('/api/transfers')
        .flush(
          { detail: { code: 'already_linked', message: 'That row is already in a confirmed transfer. Unlink it first.' } },
          { status: 409, statusText: 'Conflict' },
        );
      answer([]);
      expect(alert()).toContain('already in a confirmed transfer');
      expect(radios().length).toBe(0); // the row it was about is gone from the list
      expect(stale).toBe(1);
    });

    it('shows the API’s reason when the rows do not fit, and keeps the choice', () => {
      openRows();
      answer([mate()]);
      pickRow(20);
      button('Link')!.click();
      http
        .expectOne('/api/transfers')
        .flush(
          { detail: { code: 'amount_mismatch', message: 'The two rows must have the same amount.' } },
          { status: 400, statusText: 'Bad Request' },
        );
      fixture.detectChanges();
      expect(alert()).toContain('same amount');
      expect(radios().length).toBe(1);
      expect(radios()[0].checked).toBe(true);
      expect(stale).toBe(0);
    });

    it('goes back to the accounts without sending anything', () => {
      openRows();
      answer([mate()]);
      mode('account').click();
      fixture.detectChanges();
      expect(root().querySelector('#link-account')).not.toBeNull();
      expect(radios().length).toBe(0);
      http.expectNone('/api/transfers');
    });
  });
});
