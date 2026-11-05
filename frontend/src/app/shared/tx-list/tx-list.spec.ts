import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Component, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { Account } from '../../models/account';
import { Category } from '../../models/category';
import { Transaction, TransactionFilter } from '../../models/transaction';
import { account } from '../../testing/account-fixture';
import { buttonIn, choose, flat, tick } from '../../testing/dialog-helpers';
import { category, page, similarRows, txn } from '../../testing/transaction-fixture';
import { NO_FILTER } from '../../transactions.service';
import { TxList } from './tx-list';
import { ImportLauncher } from '../open-import';

@Component({
  imports: [TxList],
  template: `<app-tx-list [filter]="filter()" [locked]="locked()" (changed)="changes = changes + 1" />`,
})
class Host {
  readonly filter = signal<TransactionFilter>(NO_FILTER);
  readonly locked = signal(false);
  changes = 0;
}

const FIRST = '/api/transactions?limit=50&offset=0';

describe('TxList', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<Host>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [Host],
      providers: [provideRouter([{ path: 'transfers', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
  });

  afterEach(() => {
    TestBed.inject(Dialog).closeAll();
    http.verify();
  });

  const root = () => fixture.nativeElement as HTMLElement;
  const text = () => flat(root());
  const rows = () => [...root().querySelectorAll('.list .row')] as HTMLElement[];
  const days = () => [...root().querySelectorAll('.list h3.day')].map((d) => flat(d));
  const heads = () => [...root().querySelectorAll('.txhead span')].map((h) => h.textContent?.trim());
  const part = (row: HTMLElement, selector: string) => flat(row.querySelector(selector));
  // The payee line, then the category, the account and the signed amount.
  const cells = (row: HTMLElement) => [
    part(row, '.rt'),
    part(row, '.category'),
    part(row, '.acct'),
    part(row, '.amt'),
  ];
  // Everything under the payee: the pills and marks, in words.
  const under = (row: HTMLElement) => part(row, '.rmain .rs');
  const button = (label: string) => buttonIn(root(), label);
  const field = (label: string) => {
    const l = [...root().querySelectorAll('label')].find((x) => x.textContent?.trim() === label);
    return root().querySelector<HTMLInputElement & HTMLSelectElement>(`#${l?.getAttribute('for')}`)!;
  };

  function settle() {
    fixture.detectChanges();
    tick();
  }

  // The list asks for the accounts and the categories on start, and for the first page.
  function show(items: Transaction[], over: { total?: number; accounts?: Account[]; categories?: Category[] } = {}) {
    http.expectOne('/api/accounts').flush(over.accounts ?? [account()]);
    http.expectOne('/api/categories').flush(over.categories ?? [category()]);
    http.expectOne(FIRST).flush(page(items, { total: over.total ?? items.length }));
    settle();
  }

  function filterTo(patch: Partial<TransactionFilter>) {
    fixture.componentInstance.filter.set({ ...NO_FILTER, ...patch });
    settle();
  }

  describe('states', () => {
    it('says it is loading while the rows are out', () => {
      expect(root().querySelector('[role="status"]')?.textContent).toContain('Loading');
      show([]);
    });

    it('says what to do when there are no rows at all', () => {
      show([]);
      expect(text()).toContain('No transactions yet');
      const opens = vi.spyOn(TestBed.inject(ImportLauncher), 'open').mockResolvedValue();
      [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === 'Import a statement')!.click();
      expect(opens).toHaveBeenCalled();
      expect(root().querySelector('.list')).toBeNull();
      expect(text()).not.toContain('No rows match these filters');
    });

    it('says no rows match, not that there are none, when a filter is on', () => {
      show([txn()]);
      filterTo({ category: 'refund' });
      http.expectOne('/api/transactions?limit=50&offset=0&category=refund').flush(page([]));
      settle();
      expect(text()).toContain('No rows match these filters');
      expect(text()).not.toContain('No transactions yet');
      expect(root().querySelector('.list')).toBeNull();
    });

    it('says there is nothing in the dates, not that a filter hides it, when only dates are set', () => {
      show([txn()]);
      filterTo({ date_from: '2026-10-01', date_to: '2026-10-27' });
      http.expectOne('/api/transactions?limit=50&offset=0&date_from=2026-10-01&date_to=2026-10-27').flush(page([]));
      settle();
      expect(text()).toContain('No transactions in these dates');
      expect(text()).not.toContain('No rows match these filters');
      const opens = vi.spyOn(TestBed.inject(ImportLauncher), 'open').mockResolvedValue();
      [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === 'Import a statement')!.click();
      expect(opens).toHaveBeenCalled();
    });

    it('says a fixed line has no rows, without talking about filters the user did not choose', () => {
      fixture.componentInstance.locked.set(true);
      show([]);
      expect(text()).toContain('No rows to show');
      expect(text()).not.toContain('filters');
      expect(text()).not.toContain('Import a statement');
    });

    it('shows a plain error with a working retry', () => {
      http.expectOne('/api/accounts').flush([account()]);
      http.expectOne('/api/categories').flush([]);
      http.expectOne(FIRST).flush('down', { status: 500, statusText: 'Server Error' });
      settle();
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('Could not load the transactions');
      button('Retry')!.click();
      http.expectOne(FIRST).flush(page([txn()]));
      settle();
      expect(root().querySelector('[role="alert"]')).toBeNull();
      expect(rows().length).toBe(1);
    });

    it('gives the API reason when it refuses the date range', () => {
      show([txn()]);
      filterTo({ date_from: '2026-02-01', date_to: '2026-01-01' });
      http
        .expectOne('/api/transactions?limit=50&offset=0&date_from=2026-02-01&date_to=2026-01-01')
        .flush(
          { detail: { code: 'bad_range', message: 'The start date is after the end date.' } },
          { status: 400, statusText: 'Bad Request' },
        );
      settle();
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('The start date is after the end date.');
    });
  });

  describe('the rows', () => {
    it('shows the essentials: payee, category, account and amount', () => {
      show([txn()]);
      expect(heads()).toEqual(['', 'Payee', 'Category', 'Account', 'Amount']);
    });

    it('leaves the narration, the balance and the reference for the details', () => {
      show([txn({ balance_paise: 90_000, ref_no: 'TESTREF1' })]);
      expect(text()).toContain('Test Shop Two');
      expect(text()).not.toContain('UPI-TEST SHOP TWO');
      expect(text()).not.toContain('₹900.00');
      expect(text()).not.toContain('TESTREF1');
    });

    it('shows one signed amount with Dr or Cr, in Indian grouping with two decimals', () => {
      show([
        txn({ id: 3, direction: 'credit', amount_paise: 33_535_000 }),
        txn({ id: 2, direction: 'credit', amount_paise: 50_000 }),
        txn({ id: 1, direction: 'debit', amount_paise: 12_345 }),
      ]);
      expect(rows().map((r) => cells(r)[3])).toEqual(['+₹3,35,350.00 Cr', '+₹500.00 Cr', '−₹123.45 Dr']);
    });

    it('shows the description, and the account in its own column while no account is chosen', () => {
      show([txn({ account_id: 2, description: 'Test Person One' })], {
        accounts: [account(), account({ id: 2, name: 'Test Current' })],
      });
      const c = cells(rows()[0]);
      expect(c[0]).toBe('Test Person One');
      expect(c[2]).toBe('Test Current');
    });

    it('leaves the account column out once an account is chosen', () => {
      show([txn()], { accounts: [account(), account({ id: 2, name: 'Test Current' })] });
      expect(cells(rows()[0])[2]).toBe('Test Savings');
      filterTo({ account_id: 2 });
      http.expectOne('/api/transactions?limit=50&offset=0&account_id=2').flush(page([txn({ account_id: 2 })]));
      settle();
      expect(heads()).toEqual(['', 'Payee', 'Category', 'Amount']);
      expect(rows()[0].querySelector('.acct')).toBeNull();
      expect(under(rows()[0])).not.toContain('Test Current');
    });

    it('falls back to the narration when a row has no description', () => {
      show([txn({ description: '', narration: 'TEST NARRATION ONLY' })]);
      expect(cells(rows()[0])[0]).toContain('TEST NARRATION ONLY');
    });

    it('keeps the order the API gave, newest first', () => {
      show([
        txn({ id: 2, txn_date: '2026-03-09', description: 'Test Later' }),
        txn({ id: 1, txn_date: '2026-03-05', description: 'Test Earlier' }),
      ]);
      expect(rows().map((r) => cells(r)[0])).toEqual([
        expect.stringContaining('Test Later'),
        expect.stringContaining('Test Earlier'),
      ]);
    });

    it('names a rule category by its label, without a lock', () => {
      show([txn({ category_key: 'food', category_source: 'rule' })]);
      expect(cells(rows()[0])[1]).toContain('Food & Dining');
      expect(cells(rows()[0])[1]).not.toContain('Set by you');
    });

    it('says a row has no category yet', () => {
      show([txn()]);
      expect(cells(rows()[0])[1]).toContain('Untagged');
    });

    it('shows a lock with the words for a screen reader on a manual choice', () => {
      show([txn({ category_key: 'food', category_source: 'manual' })]);
      expect(cells(rows()[0])[1]).toContain('Food & Dining');
      expect(cells(rows()[0])[1]).toContain('Set by you');
      expect(rows()[0].querySelector('.category app-icon')).not.toBeNull();
    });
  });

  describe('the circle and the line under the amount', () => {
    const circle = (r: HTMLElement) => r.querySelector<HTMLElement>('.av')!;

    it('puts the initials of the payee in the circle', () => {
      show([txn({ description: 'Test Shop Two' }), txn({ id: 2, description: 'Solo' })]);
      expect(flat(circle(rows()[0]))).toBe('TS');
      expect(flat(circle(rows()[1]))).toBe('SO');
    });

    it('draws a transfer icon, not initials, for a row in a transfer', () => {
      show([txn({ transfer_link_id: 5, transfer_status: 'suggested' })]);
      expect(circle(rows()[0]).querySelector('app-icon')).not.toBeNull();
      expect(flat(circle(rows()[0]))).toBe('');
    });

    it('gives a person one colour, from the name, and a payee none', () => {
      show([
        txn({ id: 3, person_id: 1, person_name: 'Test Person One' }),
        txn({ id: 2, person_id: 1, person_name: 'Test Person One' }),
        txn({ id: 1 }),
      ]);
      const hue = (r: HTMLElement) => circle(r).style.getPropertyValue('--hue');
      expect(hue(rows()[0])).not.toBe('');
      expect(hue(rows()[0])).toBe(hue(rows()[1]));
      expect(hue(rows()[2])).toBe('');
      expect(circle(rows()[2]).hasAttribute('data-person')).toBe(false);
    });

    it('shows the channel under the amount, and nothing when the row has none', () => {
      show([txn({ id: 2, channel: 'UPI' }), txn({ id: 1, channel: null })]);
      expect(part(rows()[0], '.ra .rs')).toBe('UPI');
      expect(rows()[1].querySelector('.ra .rs')).toBeNull();
    });

    it('names the category and account under the payee for the narrow layout', () => {
      show([txn({ category_key: 'food', category_source: 'rule' })]);
      expect(part(rows()[0], '.narrow')).toBe('Food & Dining · Test Savings');
    });
  });

  describe('days', () => {
    it('puts a heading with the weekday and date above the rows of each day', () => {
      show([
        txn({ id: 3, txn_date: '2026-10-27', description: 'Test One' }),
        txn({ id: 2, txn_date: '2026-10-27', description: 'Test Two' }),
        txn({ id: 1, txn_date: '2026-10-25', description: 'Test Three' }),
      ]);
      expect(days()).toEqual(['Tue 27 Oct 2026', 'Sun 25 Oct 2026']);
      const order = [...root().querySelectorAll('.list h3.day, .list .row')].map((r) => flat(r));
      expect(order[0]).toBe('Tue 27 Oct 2026');
      expect(order[1]).toContain('Test One');
      expect(order[2]).toContain('Test Two');
      expect(order[3]).toBe('Sun 25 Oct 2026');
      expect(order[4]).toContain('Test Three');
    });

    it('does not repeat the date in the rows', () => {
      show([txn({ txn_date: '2026-10-27' })]);
      expect(flat(rows()[0])).not.toContain('27 Oct');
    });
  });

  describe('left out of the totals', () => {
    it('says a row in a confirmed transfer is left out, in words', () => {
      show([txn({ transfer_link_id: 5, transfer_status: 'confirmed' })]);
      expect(under(rows()[0])).toContain('Transfer · left out');
    });

    it('says a row whose category is left out of spend is left out', () => {
      show([txn({ category_key: 'cash', category_source: 'rule' })], {
        categories: [category({ key: 'cash', label: 'Cash withdrawal', exclude_from_spend: true })],
      });
      expect(under(rows()[0])).toContain('Left out of totals');
    });

    it('does not say a row in a suggested transfer is left out, which the totals still count', () => {
      show([txn({ transfer_link_id: 5, transfer_status: 'suggested' })]);
      expect(under(rows()[0])).not.toContain('left out');
      expect(under(rows()[0])).not.toContain('Left out');
    });

    it('does not label an ordinary row', () => {
      show([txn({ category_key: 'food', category_source: 'rule' })]);
      expect(under(rows()[0])).not.toContain('eft out');
    });
  });

  describe('marks', () => {
    it('leaves a clean row unmarked', () => {
      show([txn()]);
      expect(rows()[0].hasAttribute('data-flagged')).toBe(false);
      expect(rows()[0].querySelectorAll('.mark').length).toBe(0);
    });

    it('marks a flagged row with an icon and says why in words', () => {
      show([txn({ flags: ['balance-break'] })]);
      expect(rows()[0].hasAttribute('data-flagged')).toBe(true);
      expect(under(rows()[0])).toContain('Flagged: Balance break');
      expect(rows()[0].querySelector('.mark.flagged app-icon')).not.toBeNull();
    });

    it('marks an over-long narration and a header line read as a row', () => {
      show([txn({ id: 2, flags: ['long-narration'] }), txn({ id: 1, flags: ['header-text'] })]);
      expect(rows()[0].textContent).toContain('Long narration');
      expect(rows()[1].textContent).toContain('Header text');
      expect(rows().every((r) => r.hasAttribute('data-flagged'))).toBe(true);
    });

    it('lists several flags on one row', () => {
      show([txn({ flags: ['balance-break', 'long-narration'] })]);
      expect(rows()[0].textContent).toContain('Balance break');
      expect(rows()[0].textContent).toContain('Long narration');
    });

    it('says in words that a row is in a confirmed or a suggested transfer, with the strength of a suggestion', () => {
      show([
        txn({ id: 3, transfer_link_id: 5, transfer_status: 'confirmed', transfer_score: 90 }),
        txn({ id: 2, transfer_link_id: 6, transfer_status: 'suggested', transfer_score: 72 }),
        txn({ id: 1, transfer_link_id: 7, transfer_status: 'suggested', transfer_score: null }),
      ]);
      expect(under(rows()[0])).toContain('Transfer · left out');
      expect(under(rows()[0])).not.toContain('of 100');
      expect(under(rows()[1])).toContain('Transfer? · 72 of 100');
      expect(part(rows()[2], '.pill')).toBe('Transfer?');
      expect(rows()[1].querySelector('.pill')?.getAttribute('title')).toBe('Transfer: suggested, not yet applied');
    });

    it('says a row has a note', () => {
      show([txn({ id: 2, note: 'Test note text' }), txn({ id: 1 })]);
      expect(under(rows()[0])).toContain('Has a note');
      expect(under(rows()[1])).not.toContain('Has a note');
    });

    it('does not show the note itself in the list', () => {
      show([txn({ note: 'Test note text' })]);
      expect(text()).not.toContain('Test note text');
    });
  });

  describe('the filter', () => {
    it('sends each filter it is given, and starts again from the first page when it changes', () => {
      show([txn()], { total: 120 });
      button('Next')!.click();
      http.expectOne('/api/transactions?limit=50&offset=50').flush(page([txn({ id: 51 })], { total: 120, offset: 50 }));
      settle();
      filterTo({ category: 'food', direction: 'debit', transfer: 'not_confirmed', date_from: '2026-01-01', date_to: '2026-01-31' });
      http
        .expectOne('/api/transactions?limit=50&offset=0&date_from=2026-01-01&date_to=2026-01-31&category=food&transfer=not_confirmed&direction=debit')
        .flush(page([txn()]));
    });

    it('sends the kind of row it is given', () => {
      show([txn()]);
      filterTo({ kind: 'review' });
      http.expectOne('/api/transactions?limit=50&offset=0&kind=review').flush(page([txn()]));
    });

    it('does not ask again when the same filter arrives', () => {
      show([txn()]);
      fixture.componentInstance.filter.set(NO_FILTER);
      settle();
      http.expectNone(FIRST);
    });
  });

  describe('paging', () => {
    it('says which rows are shown out of how many, and which page', () => {
      show([txn()], { total: 120 });
      expect(text()).toContain('Showing 1–1 of 120');
      expect(text()).toContain('of 3');
      expect(field('Page').value).toBe('1');
    });

    it('has no previous or first page on the first page, and no next or last on the last', () => {
      show([txn()], { total: 120 });
      expect(button('First')!.disabled).toBe(true);
      expect(button('Previous')!.disabled).toBe(true);
      expect(button('Next')!.disabled).toBe(false);
      expect(button('Last')!.disabled).toBe(false);
      button('Last')!.click();
      http.expectOne('/api/transactions?limit=50&offset=100').flush(page([txn({ id: 101 })], { total: 120, offset: 100 }));
      settle();
      expect(button('Next')!.disabled).toBe(true);
      expect(button('Last')!.disabled).toBe(true);
      expect(button('First')!.disabled).toBe(false);
      expect(field('Page').value).toBe('3');
    });

    it('has one page, with every move disabled, when the rows fit', () => {
      show([txn()], { total: 1 });
      for (const b of ['First', 'Previous', 'Next', 'Last']) expect(button(b)!.disabled).toBe(true);
      expect(text()).toContain('of 1');
    });

    it('goes to the next page and back, keeping the filters', () => {
      show([txn()], { total: 120 });
      filterTo({ category: 'food' });
      http.expectOne('/api/transactions?limit=50&offset=0&category=food').flush(page([txn()], { total: 120 }));
      settle();
      button('Next')!.click();
      http
        .expectOne('/api/transactions?limit=50&offset=50&category=food')
        .flush(page([txn({ id: 51 })], { total: 120, offset: 50 }));
      settle();
      expect(text()).toContain('Showing 51–51 of 120');
      expect(field('Page').value).toBe('2');
      button('Previous')!.click();
      http.expectOne('/api/transactions?limit=50&offset=0&category=food').flush(page([txn()], { total: 120 }));
    });

    it('goes to the first and the last page, keeping the filters', () => {
      show([txn()], { total: 120 });
      filterTo({ category: 'food' });
      http.expectOne('/api/transactions?limit=50&offset=0&category=food').flush(page([txn()], { total: 120 }));
      settle();
      button('Last')!.click();
      http
        .expectOne('/api/transactions?limit=50&offset=100&category=food')
        .flush(page([txn({ id: 101 })], { total: 120, offset: 100 }));
      settle();
      button('First')!.click();
      http.expectOne('/api/transactions?limit=50&offset=0&category=food').flush(page([txn()], { total: 120 }));
    });

    function jump(value: string) {
      const input = field('Page');
      input.value = value;
      root().querySelector('form.jump')!.dispatchEvent(new Event('submit', { cancelable: true }));
      settle();
    }

    it('goes to a typed page, keeping the filters', () => {
      show([txn()], { total: 120 });
      filterTo({ category: 'food' });
      http.expectOne('/api/transactions?limit=50&offset=0&category=food').flush(page([txn()], { total: 120 }));
      settle();
      jump('3');
      http
        .expectOne('/api/transactions?limit=50&offset=100&category=food')
        .flush(page([txn({ id: 101 })], { total: 120, offset: 100 }));
      settle();
      expect(field('Page').value).toBe('3');
    });

    it('uses the Go button for a typed page', () => {
      show([txn()], { total: 120 });
      field('Page').value = '2';
      button('Go')!.click();
      http.expectOne('/api/transactions?limit=50&offset=50').flush(page([txn({ id: 51 })], { total: 120, offset: 50 }));
    });

    it.each(['0', '4', '-1', '2.5', 'abc', '', '  '])('does not send the page %j, says the range, and puts the page back', (typed) => {
      show([txn()], { total: 120 });
      jump(typed);
      http.expectNone((r) => r.url === '/api/transactions');
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('Enter a page from 1 to 3.');
      expect(field('Page').value).toBe('1');
      expect(field('Page').getAttribute('aria-invalid')).toBe('true');
    });

    it('does not ask again for the page it is on', () => {
      show([txn()], { total: 120 });
      jump('1');
      http.expectNone((r) => r.url === '/api/transactions');
    });

    it('takes the message away once a good page is sent', () => {
      show([txn()], { total: 120 });
      jump('9');
      jump('2');
      http.expectOne('/api/transactions?limit=50&offset=50').flush(page([txn({ id: 51 })], { total: 120, offset: 50 }));
      settle();
      expect(root().querySelector('[role="alert"]')).toBeNull();
    });

    it('offers 25, 50, 75 and 100 rows per page, 50 to begin with', () => {
      show([txn()], { total: 120 });
      const sizes = [...field('Rows per page').querySelectorAll('option')].map((o) => o.textContent?.trim());
      expect(sizes).toEqual(['25', '50', '75', '100']);
      expect(field('Rows per page').value).toBe('50');
    });

    it('changes the page size, starting again from the first page with the filters kept', () => {
      show([txn()], { total: 120 });
      filterTo({ category: 'food' });
      http.expectOne('/api/transactions?limit=50&offset=0&category=food').flush(page([txn()], { total: 120 }));
      settle();
      button('Next')!.click();
      http
        .expectOne('/api/transactions?limit=50&offset=50&category=food')
        .flush(page([txn({ id: 51 })], { total: 120, offset: 50 }));
      settle();
      choose(field('Rows per page'), '25');
      http.expectOne('/api/transactions?limit=25&offset=0&category=food').flush(page([txn()], { total: 120, limit: 25 }));
      settle();
      expect(field('Rows per page').value).toBe('25');
      expect(text()).toContain('of 5');
      button('Next')!.click();
      http
        .expectOne('/api/transactions?limit=25&offset=25&category=food')
        .flush(page([txn({ id: 26 })], { total: 120, limit: 25, offset: 25 }));
    });

    it('has no next page when the page size covers every row', () => {
      show([txn()], { total: 80 });
      expect(button('Next')!.disabled).toBe(false);
      choose(field('Rows per page'), '100');
      http.expectOne('/api/transactions?limit=100&offset=0').flush(page([txn()], { total: 80, limit: 100 }));
      settle();
      expect(button('Next')!.disabled).toBe(true);
      expect(button('Last')!.disabled).toBe(true);
    });
  });

  describe('details', () => {
    const detail = () => document.querySelector('app-tx-detail');

    it('makes the whole row a real button, so Enter opens the details', () => {
      show([txn()]);
      expect(rows()[0].tagName).toBe('BUTTON');
      expect(rows()[0].getAttribute('type')).toBe('button');
      expect(rows()[0].querySelector('.rt')?.textContent?.trim()).toBe('Test Shop Two');
    });

    it('opens the full details of a row on a click, with what the list leaves out', () => {
      show([txn({ narration: 'UPI-TEST FULL NARRATION', balance_paise: 90_000 })]);
      expect(detail()).toBeNull();
      (rows()[0] as HTMLButtonElement).click();
      http.expectOne('/api/people').flush({ items: [] });
      http.match((r) => r.url.startsWith('/api/people/row-suggestions')).forEach((r) => r.flush({ items: [] }));
      tick();
      expect(detail()).not.toBeNull();
      expect(flat(detail())).toContain('UPI-TEST FULL NARRATION');
      expect(flat(detail())).toContain('₹900.00');
    });

    it('opens the details from a click anywhere on the row, once', () => {
      show([txn()]);
      rows()[0].querySelector<HTMLElement>('.category')!.click();
      http.expectOne('/api/people').flush({ items: [] });
      http.match((r) => r.url.startsWith('/api/people/row-suggestions')).forEach((r) => r.flush({ items: [] }));
      tick();
      expect(document.querySelectorAll('app-tx-detail').length).toBe(1);
    });

    it('opens one dialog, not two, when the button is clicked', () => {
      show([txn()]);
      (rows()[0] as HTMLButtonElement).click();
      http.expectOne('/api/people').flush({ items: [] });
      http.match((r) => r.url.startsWith('/api/people/row-suggestions')).forEach((r) => r.flush({ items: [] }));
      tick();
      expect(document.querySelectorAll('app-tx-detail').length).toBe(1);
    });

    it('gives the focus back to the row’s button when the dialog closes', async () => {
      show([txn()]);
      const open = (rows()[0] as HTMLButtonElement);
      open.focus();
      open.click();
      http.expectOne('/api/people').flush({ items: [] });
      http.match((r) => r.url.startsWith('/api/people/row-suggestions')).forEach((r) => r.flush({ items: [] }));
      tick();
      detail()!.querySelector<HTMLButtonElement>('button[aria-label="Close"]')!.click();
      tick();
      await fixture.whenStable();
      expect(document.activeElement).toBe(open);
    });

    it('opens as a bottom sheet on a phone: its panel is the shared sheet panel', () => {
      show([txn()]);
      (rows()[0] as HTMLButtonElement).click();
      http.expectOne('/api/people').flush({ items: [] });
      http.match((r) => r.url.startsWith('/api/people/row-suggestions')).forEach((r) => r.flush({ items: [] }));
      tick();
      const pane = document.querySelector('.cdk-overlay-pane')!;
      expect(pane.classList.contains('ft-dialog')).toBe(true);
      expect(pane.classList.contains('ft-sheet')).toBe(true);
    });

    it('closes on Escape and gives the focus back to the row’s button', async () => {
      show([txn()]);
      const open = (rows()[0] as HTMLButtonElement);
      open.focus();
      open.click();
      http.expectOne('/api/people').flush({ items: [] });
      http.match((r) => r.url.startsWith('/api/people/row-suggestions')).forEach((r) => r.flush({ items: [] }));
      tick();
      detail()!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', keyCode: 27, bubbles: true }));
      tick();
      await fixture.whenStable();
      expect(detail()).toBeNull();
      expect(document.activeElement).toBe(open);
    });

    it('gives the focus to the row’s new button when the list was drawn again behind the dialog', async () => {
      show([txn({ id: 7 })]);
      const open = (rows()[0] as HTMLButtonElement);
      open.focus();
      open.click();
      http.expectOne('/api/people').flush({ items: [] });
      http.match((r) => r.url.startsWith('/api/people/row-suggestions')).forEach((r) => r.flush({ items: [] }));
      tick();
      // the rows are gone for a moment and come back as new elements
      fixture.componentInstance.filter.set({ ...NO_FILTER, category: 'food' });
      settle();
      http.expectOne('/api/transactions?limit=50&offset=0&category=food').flush(page([txn({ id: 7 })]));
      settle();
      const redrawn = (rows()[0] as HTMLButtonElement);
      expect(redrawn).not.toBe(open);
      detail()!.querySelector<HTMLButtonElement>('button[aria-label="Close"]')!.click();
      tick();
      await fixture.whenStable();
      expect(document.activeElement).toBe(redrawn);
    });

    function changeCategory(key: string) {
      (rows()[0] as HTMLButtonElement).click();
      http.expectOne('/api/people').flush({ items: [] });
      http.match((r) => r.url.startsWith('/api/people/row-suggestions')).forEach((r) => r.flush({ items: [] }));
      tick();
      choose(detail()!.querySelector<HTMLSelectElement>('[data-category-select]')!, key);
    }

    it('shows a change made in the details in the list at once, and tells its owner', () => {
      show([txn({ id: 1 })], { categories: [category(), category({ key: 'refund', label: 'Refund' })] });
      changeCategory('refund');
      http.expectOne('/api/transactions/1').flush(txn({ id: 1, category_key: 'refund', category_source: 'manual' }));
      http.expectOne('/api/transactions/1/similar').flush(similarRows([]));
      tick();
      fixture.detectChanges();
      expect(cells(rows()[0])[1]).toContain('Refund');
      expect(cells(rows()[0])[1]).toContain('Set by you');
      expect(fixture.componentInstance.changes).toBe(1);
    });

    it('reloads its own page quietly after rows are changed together', () => {
      show([txn({ id: 1 })], { categories: [category(), category({ key: 'refund', label: 'Refund' })] });
      changeCategory('refund');
      http.expectOne('/api/transactions/1').flush(txn({ id: 1, category_key: 'refund', category_source: 'manual' }));
      http.expectOne('/api/transactions/1/similar').flush(similarRows([txn({ id: 10 })]));
      tick();
      detail()!.querySelector<HTMLButtonElement>('button.apply')!.click();
      http.expectOne('/api/transactions/1/similar/apply').flush({ changed: 1 });
      http.expectOne(FIRST).flush(page([txn({ id: 1, category_key: 'refund', category_source: 'manual' })]));
      settle();
      expect(root().querySelector('[role="status"]')).toBeNull(); // quiet: the rows stayed on screen
      expect(fixture.componentInstance.changes).toBe(2);
    });
  });
});
