import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { Account } from '../../models/account';
import { Category } from '../../models/category';
import { Transaction } from '../../models/transaction';
import { account } from '../../testing/account-fixture';
import { category, page, txn } from '../../testing/transaction-fixture';
import { Transactions } from './transactions';

const FIRST = '/api/transactions?limit=50&offset=0';

// The page is the filters and the shared list. The list's own behaviour (rows, marks, paging, the details
// dialog) is in tx-list.spec.ts and tx-detail.spec.ts.
describe('Transactions page', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<Transactions>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [Transactions],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(Transactions);
    fixture.detectChanges();
  });

  afterEach(() => {
    TestBed.inject(Dialog).closeAll();
    http.verify();
  });

  const root = () => fixture.nativeElement as HTMLElement;
  const text = () => root().textContent?.replace(/\s+/g, ' ') ?? '';
  const rows = () => [...root().querySelectorAll('table.rows tbody tr')] as HTMLElement[];
  const button = (label: string) =>
    [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === label);
  const field = (label: string) => {
    const l = [...root().querySelectorAll('label')].find((x) => x.textContent?.trim() === label);
    return root().querySelector<HTMLInputElement & HTMLSelectElement>(`#${l?.getAttribute('for')}`)!;
  };

  function choose(label: string, value: string) {
    const el = field(label);
    el.value = value;
    el.dispatchEvent(new Event('change'));
    fixture.detectChanges();
  }

  // The list asks for the accounts, the categories and the first page on start.
  function show(
    items: Transaction[],
    over: { total?: number; accounts?: Account[]; categories?: Category[] } = {},
  ) {
    http.expectOne('/api/accounts').flush(over.accounts ?? [account()]);
    http.expectOne('/api/categories').flush(over.categories ?? [category()]);
    http.expectOne(FIRST).flush(page(items, { total: over.total ?? items.length }));
    fixture.detectChanges();
  }

  describe('the page', () => {
    it('has a heading and a lede that matches the compact list', () => {
      show([txn()]);
      expect(root().querySelector('h1')?.textContent).toBe('Transactions');
      expect(text()).toContain('Choose a row to see its narration, balance and reference');
      expect(text()).not.toContain('Debit and credit are separate columns');
    });

    it('shows the compact list under the filters: date, description, category and amount', () => {
      show([txn()]);
      const heads = [...root().querySelectorAll('table.rows thead th')].map((h) => h.textContent?.trim());
      expect(heads).toEqual(['Date', 'Description', 'Category', 'Amount']);
      expect(rows().length).toBe(1);
    });

    it('says it is loading, then what to do when there are no rows at all', () => {
      expect(root().querySelector('[role="status"]')?.textContent).toContain('Loading');
      show([]);
      expect(text()).toContain('No transactions yet');
      expect(root().querySelector('a[href="/imports"]')).not.toBeNull();
    });

    it('shows a plain error with a working retry', () => {
      http.expectOne('/api/accounts').flush([account()]);
      http.expectOne('/api/categories').flush([]);
      http.expectOne(FIRST).flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('Could not load the transactions');
      button('Retry')!.click();
      http.expectOne(FIRST).flush(page([txn()]));
      fixture.detectChanges();
      expect(rows().length).toBe(1);
    });

    it('gives the API reason when it refuses the date range', () => {
      show([txn()]);
      choose('From', '2026-02-01');
      http.expectOne('/api/transactions?limit=50&offset=0&date_from=2026-02-01').flush(page([txn()]));
      choose('To', '2026-01-01');
      http
        .expectOne('/api/transactions?limit=50&offset=0&date_from=2026-02-01&date_to=2026-01-01')
        .flush(
          { detail: { code: 'bad_range', message: 'The start date is after the end date.' } },
          { status: 400, statusText: 'Bad Request' },
        );
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('The start date is after the end date.');
    });
  });

  describe('filters', () => {
    beforeEach(() =>
      show([txn()], {
        accounts: [account(), account({ id: 2, name: 'Test Current' })],
        categories: [category(), category({ key: 'refund', label: 'Refund' })],
      }),
    );

    it('offers every account, every category and uncategorised rows', () => {
      const labels = (name: string) => [...field(name).querySelectorAll('option')].map((o) => o.textContent?.trim());
      expect(labels('Account')).toEqual(['All accounts', 'Test Savings', 'Test Current']);
      expect(labels('Category')).toEqual(['All categories', 'Uncategorised', 'Food & Dining', 'Refund']);
    });

    it('asks for one account and starts again from the first page', () => {
      choose('Account', '2');
      http.expectOne('/api/transactions?limit=50&offset=0&account_id=2').flush(page([txn()]));
    });

    it('leaves the account name out of the rows once an account is chosen', () => {
      expect(rows()[0].textContent).toContain('Test Savings');
      choose('Account', '1');
      http.expectOne('/api/transactions?limit=50&offset=0&account_id=1').flush(page([txn()]));
      fixture.detectChanges();
      expect(rows()[0].textContent).not.toContain('Test Savings');
    });

    it('asks for a date range', () => {
      choose('From', '2026-01-01');
      http.expectOne('/api/transactions?limit=50&offset=0&date_from=2026-01-01').flush(page([txn()]));
      choose('To', '2026-01-31');
      http
        .expectOne('/api/transactions?limit=50&offset=0&date_from=2026-01-01&date_to=2026-01-31')
        .flush(page([txn()]));
    });

    it('asks for a category', () => {
      choose('Category', 'refund');
      http.expectOne('/api/transactions?limit=50&offset=0&category=refund').flush(page([txn()]));
    });

    it('asks for uncategorised rows with their own parameter', () => {
      choose('Category', '@uncategorised');
      http.expectOne('/api/transactions?limit=50&offset=0&uncategorised=true').flush(page([txn()]));
    });

    it('asks for flagged rows only', () => {
      const box = field('Flagged rows only');
      box.checked = true;
      box.dispatchEvent(new Event('change'));
      fixture.detectChanges();
      http.expectOne('/api/transactions?limit=50&offset=0&flagged=true').flush(page([txn()]));
    });

    it('offers the transfer filter in words', () => {
      const options = [...field('Transfers').querySelectorAll('option')].map((o) => o.textContent?.trim());
      expect(options).toEqual(['All rows', 'Not in a transfer', 'Suggested, not yet applied', 'Confirmed']);
    });

    it('asks for rows in a confirmed, a suggested or no transfer, and for all again', () => {
      choose('Transfers', 'confirmed');
      http.expectOne('/api/transactions?limit=50&offset=0&transfer=confirmed').flush(page([txn()]));
      choose('Transfers', 'none');
      http.expectOne('/api/transactions?limit=50&offset=0&transfer=none').flush(page([txn()]));
      choose('Transfers', 'suggested');
      http.expectOne('/api/transactions?limit=50&offset=0&transfer=suggested').flush(page([txn()]));
      choose('Transfers', '');
      http.expectOne(FIRST).flush(page([txn()]));
    });

    it('counts the transfer filter as a filter: it can be cleared, and an empty result says no rows match', () => {
      choose('Transfers', 'confirmed');
      http.expectOne('/api/transactions?limit=50&offset=0&transfer=confirmed').flush(page([]));
      fixture.detectChanges();
      expect(text()).toContain('No rows match these filters');
      button('Clear filters')!.click();
      fixture.detectChanges();
      http.expectOne(FIRST).flush(page([txn()]));
      fixture.detectChanges();
      expect(field('Transfers').value).toBe('');
    });

    it('shows a clear button only while a filter is on, and clears them all', () => {
      expect(button('Clear filters')).toBeUndefined();
      choose('Category', 'refund');
      http.expectOne('/api/transactions?limit=50&offset=0&category=refund').flush(page([txn()]));
      fixture.detectChanges();
      button('Clear filters')!.click();
      fixture.detectChanges();
      http.expectOne(FIRST).flush(page([txn()]));
      fixture.detectChanges();
      expect(field('Category').value).toBe('');
      expect(button('Clear filters')).toBeUndefined();
    });

    it('says no rows match, not that there are none, and offers to clear the filters', () => {
      choose('Category', 'refund');
      http.expectOne('/api/transactions?limit=50&offset=0&category=refund').flush(page([]));
      fixture.detectChanges();
      expect(text()).toContain('No rows match these filters');
      expect(text()).not.toContain('No transactions yet');
      expect(root().querySelector('table')).toBeNull();
      expect(field('Category')).not.toBeNull(); // the filters stay, so they can be changed
      button('Clear filters')!.click();
      fixture.detectChanges();
      http.expectOne(FIRST).flush(page([txn()]));
      fixture.detectChanges();
      expect(rows().length).toBe(1);
    });

    it('keeps the filters when it goes to another page', () => {
      choose('Category', 'refund');
      http.expectOne('/api/transactions?limit=50&offset=0&category=refund').flush(page([txn()], { total: 120 }));
      fixture.detectChanges();
      button('Next')!.click();
      http
        .expectOne('/api/transactions?limit=50&offset=50&category=refund')
        .flush(page([txn({ id: 51 })], { total: 120, offset: 50 }));
    });
  });
});
