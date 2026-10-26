import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { vi } from 'vitest';
import { Account } from '../../models/account';
import { Category } from '../../models/category';
import { Transaction } from '../../models/transaction';
import { TransferLink } from '../../models/transfer';
import { account } from '../../testing/account-fixture';
import { category, page, similarRows, txn } from '../../testing/transaction-fixture';
import { link } from '../../testing/transfer-fixture';
import { Transactions } from './transactions';

const FIRST = '/api/transactions?limit=50&offset=0';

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

  afterEach(() => http.verify());

  const root = () => fixture.nativeElement as HTMLElement;
  const text = () => root().textContent?.replace(/\s+/g, ' ') ?? '';
  const rows = () => [...root().querySelectorAll('table.rows tbody tr')] as HTMLElement[];
  const cells = (row: HTMLElement) => [...row.querySelectorAll('td')].map((c) => c.textContent?.replace(/\s+/g, ' ').trim());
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

  // The page asks for the transactions, the accounts and the categories on start.
  function show(
    items: Transaction[],
    over: { total?: number; accounts?: Account[]; categories?: Category[] } = {},
  ) {
    http.expectOne('/api/accounts').flush(over.accounts ?? [account()]);
    http.expectOne('/api/categories').flush(over.categories ?? [category()]);
    http.expectOne(FIRST).flush(page(items, { total: over.total ?? items.length }));
    fixture.detectChanges();
  }

  describe('states', () => {
    it('says it is loading while the rows are out', () => {
      expect(root().querySelector('[role="status"]')?.textContent).toContain('Loading');
      show([]);
    });

    it('says what to do when there are no rows at all', () => {
      show([]);
      expect(text()).toContain('No transactions yet');
      expect(root().querySelector('a[href="/imports"]')).not.toBeNull();
      expect(root().querySelector('table')).toBeNull();
      expect(text()).not.toContain('No rows match these filters');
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
      expect(root().querySelector('[role="alert"]')).toBeNull();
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

  describe('the table', () => {
    it('has the bank’s columns, with debit and credit apart', () => {
      show([txn()]);
      const heads = [...root().querySelectorAll('table.rows thead th')].map((h) => h.textContent?.trim());
      expect(heads).toEqual(['Date', 'Narration', 'Category', 'Debit', 'Credit', 'Balance']);
    });

    it('puts a debit in the debit column and a credit in the credit column', () => {
      show([
        txn({ id: 2, direction: 'credit', amount_paise: 50_000, balance_paise: 140_000 }),
        txn({ id: 1, direction: 'debit', amount_paise: 12_345 }),
      ]);
      const [credit, debit] = rows().map(cells);
      // date, narration, category, debit, credit, balance
      expect([credit[3], credit[4]]).toEqual(['', '₹500.00']);
      expect([debit[3], debit[4]]).toEqual(['₹123.45', '']);
    });

    it('shows amounts and balance in Indian grouping with two decimals', () => {
      show([txn({ amount_paise: 33_535_000, balance_paise: 123_456_789 })]);
      const c = cells(rows()[0]);
      expect(c[3]).toBe('₹3,35,350.00');
      expect(c[5]).toBe('₹12,34,567.89');
    });

    it('shows a row without a printed balance as a dash', () => {
      show([txn({ balance_paise: null })]);
      expect(cells(rows()[0])[5]).toBe('—');
    });

    it('shows the date, the account and the full narration', () => {
      show([txn({ txn_date: '2026-03-05', account_id: 2 })], {
        accounts: [account(), account({ id: 2, name: 'Test Current' })],
      });
      const row = rows()[0].textContent?.replace(/\s+/g, ' ') ?? '';
      expect(row).toContain('05 Mar 2026');
      expect(row).toContain('Test Current');
      expect(row).toContain('UPI-TEST SHOP TWO-TESTSHOP@YBL');
    });

    it('keeps the order the API gave, newest first', () => {
      show([txn({ id: 2, txn_date: '2026-03-09' }), txn({ id: 1, txn_date: '2026-03-05' })]);
      expect(rows().map((r) => cells(r)[0]?.slice(0, 11))).toEqual(['09 Mar 2026', '05 Mar 2026']);
    });
  });

  describe('flags', () => {
    it('leaves a clean row unmarked', () => {
      show([txn()]);
      expect(rows()[0].hasAttribute('data-flagged')).toBe(false);
    });

    it('marks a flagged row and says why in words', () => {
      show([txn({ flags: ['balance-break'] })]);
      expect(rows()[0].hasAttribute('data-flagged')).toBe(true);
      expect(rows()[0].textContent).toContain('Balance break');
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
  });

  describe('categories', () => {
    it('names a rule category by its label', () => {
      show([txn({ category_key: 'food', category_source: 'rule' })]);
      expect(cells(rows()[0])[2]).toContain('Food & Dining');
      expect(cells(rows()[0])[2]).not.toContain('Set by you');
    });

    it('says a row has no category yet', () => {
      show([txn()]);
      expect(cells(rows()[0])[2]).toContain('Uncategorised');
    });

    it('shows a lock and says so in words on a manual choice', () => {
      show([txn({ category_key: 'food', category_source: 'manual' })]);
      expect(cells(rows()[0])[2]).toContain('Food & Dining');
      expect(cells(rows()[0])[2]).toContain('Set by you');
      expect(rows()[0].querySelector('app-icon')).not.toBeNull();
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
      http.expectOne(FIRST).flush(page([txn()]));
      fixture.detectChanges();
      expect(rows().length).toBe(1);
    });
  });

  describe('paging', () => {
    it('says which rows are shown out of how many', () => {
      show([txn()], { total: 120 });
      expect(text()).toContain('Showing 1–1 of 120');
    });

    it('goes to the next page and back, keeping the filters', () => {
      show([txn()], { total: 120 });
      expect(button('Previous')!.disabled).toBe(true);
      choose('Category', 'food');
      http.expectOne('/api/transactions?limit=50&offset=0&category=food').flush(page([txn()], { total: 120 }));
      fixture.detectChanges();
      button('Next')!.click();
      http
        .expectOne('/api/transactions?limit=50&offset=50&category=food')
        .flush(page([txn({ id: 51 })], { total: 120, offset: 50 }));
      fixture.detectChanges();
      expect(text()).toContain('Showing 51–51 of 120');
      expect(button('Previous')!.disabled).toBe(false);
      button('Previous')!.click();
      http.expectOne('/api/transactions?limit=50&offset=0&category=food').flush(page([txn()], { total: 120 }));
    });

    it('offers 25, 50, 75 and 100 rows per page, 50 to begin with', () => {
      show([txn()], { total: 120 });
      const sizes = [...field('Rows per page').querySelectorAll('option')].map((o) => o.textContent?.trim());
      expect(sizes).toEqual(['25', '50', '75', '100']);
      expect(field('Rows per page').value).toBe('50');
    });

    it('changes the page size, starting again from the first page with the filters kept', () => {
      show([txn()], { total: 120 });
      choose('Category', 'food');
      http.expectOne('/api/transactions?limit=50&offset=0&category=food').flush(page([txn()], { total: 120 }));
      fixture.detectChanges();
      button('Next')!.click();
      http
        .expectOne('/api/transactions?limit=50&offset=50&category=food')
        .flush(page([txn({ id: 51 })], { total: 120, offset: 50 }));
      fixture.detectChanges();

      choose('Rows per page', '25');
      http.expectOne('/api/transactions?limit=25&offset=0&category=food').flush(page([txn()], { total: 120, limit: 25 }));
      fixture.detectChanges();
      expect(field('Rows per page').value).toBe('25');
      button('Next')!.click();
      http
        .expectOne('/api/transactions?limit=25&offset=25&category=food')
        .flush(page([txn({ id: 26 })], { total: 120, limit: 25, offset: 25 }));
    });

    it('has no next page when the page size covers every row', () => {
      show([txn()], { total: 80 });
      expect(button('Next')!.disabled).toBe(false);
      choose('Rows per page', '100');
      http.expectOne('/api/transactions?limit=100&offset=0').flush(page([txn()], { total: 80, limit: 100 }));
      fixture.detectChanges();
      expect(button('Next')!.disabled).toBe(true);
    });

    it('has no next page on the last page', () => {
      show([txn()], { total: 1 });
      expect(button('Next')!.disabled).toBe(true);
    });

    it('goes back to the first page when a filter changes', () => {
      show([txn()], { total: 120 });
      button('Next')!.click();
      http.expectOne('/api/transactions?limit=50&offset=50').flush(page([txn({ id: 51 })], { total: 120, offset: 50 }));
      fixture.detectChanges();
      choose('Category', 'food');
      http.expectOne('/api/transactions?limit=50&offset=0&category=food').flush(page([txn()]));
    });
  });

  it('copies the full narration', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
    show([txn({ narration: 'UPI-TEST NARRATION' })]);
    root().querySelector<HTMLButtonElement>('button[aria-label^="Copy narration"]')!.click();
    expect(writeText).toHaveBeenCalledWith('UPI-TEST NARRATION');
  });

  describe('changing a category', () => {
    const cats = [category(), category({ key: 'refund', label: 'Refund', kind: 'income' })];

    beforeEach(() =>
      show(
        [txn({ id: 1 }), txn({ id: 2, txn_date: '2026-03-04', category_key: 'refund', category_source: 'rule' })],
        { categories: cats, accounts: [account(), account({ id: 2, name: 'Test Current' })] },
      ),
    );

    const changeButton = (row: number) => rows()[row].querySelector<HTMLButtonElement>('button.change')!;
    const editor = (row: number) => rows()[row].querySelector<HTMLSelectElement>('select.editor');
    const panel = () => root().querySelector('[aria-label="Similar rows"]');
    const live = () => root().querySelector('.notice')?.textContent ?? '';
    const checks = () => [...(panel()?.querySelectorAll<HTMLInputElement>('input[type="checkbox"]') ?? [])];
    const applyButton = () => panel()!.querySelector<HTMLButtonElement>('button.apply')!;

    function save(row: number, key: string) {
      changeButton(row).click();
      fixture.detectChanges();
      const el = editor(row)!;
      el.value = key;
      el.dispatchEvent(new Event('change'));
      fixture.detectChanges();
    }

    // The edit is saved, then the API is asked for rows that look like it.
    function saved(id: number, key: string, similar = similarRows([])) {
      http.expectOne('/api/transactions/' + id).flush(txn({ id, category_key: key, category_source: 'manual' }));
      http.expectOne('/api/transactions/' + id + '/similar').flush(similar);
      fixture.detectChanges();
    }

    const others = [
      txn({
        id: 10,
        txn_date: '2026-02-01',
        narration: 'UPI-TEST SHOP TWO-TESTSHOP@YBL-1-A',
        category_key: 'refund',
        category_source: 'rule',
      }),
      txn({ id: 11, txn_date: '2026-01-15', narration: 'UPI-TESTSHOP PRIVATE-TESTSHOP@YBL-2-B', account_id: 2 }),
    ];

    it('offers a change on every row and opens a category list only when asked', () => {
      expect(rows().every((r) => r.querySelector('button.change') !== null)).toBe(true);
      expect(editor(0)).toBeNull();
      changeButton(0).click();
      fixture.detectChanges();
      expect(changeButton(0).getAttribute('aria-expanded')).toBe('true');
      const options = [...editor(0)!.querySelectorAll('option')].map((o) => o.textContent?.trim());
      expect(options).toEqual(['Choose a category', 'Food & Dining', 'Refund']);
      http.expectNone((r) => r.method === 'PATCH');
    });

    it('closes the list on Escape without sending anything', () => {
      changeButton(0).click();
      fixture.detectChanges();
      editor(0)!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
      fixture.detectChanges();
      expect(editor(0)).toBeNull();
      http.expectNone((r) => r.method === 'PATCH');
    });

    it('saves the choice for that row only, marks it manual with a lock, and says so', () => {
      save(0, 'food');
      const patch = http.expectOne('/api/transactions/1');
      expect(patch.request.method).toBe('PATCH');
      expect(patch.request.body).toEqual({ category_key: 'food' });
      patch.flush(txn({ id: 1, category_key: 'food', category_source: 'manual' }));
      http.expectOne('/api/transactions/1/similar').flush(similarRows([]));
      fixture.detectChanges();
      expect(cells(rows()[0])[2]).toContain('Food & Dining');
      expect(cells(rows()[0])[2]).toContain('Set by you');
      expect(rows()[0].querySelector('app-icon')).not.toBeNull();
      expect(cells(rows()[1])[2]).not.toContain('Set by you');
      expect(editor(0)).toBeNull();
      expect(live()).toContain('Set Food & Dining on the row of 05 Mar 2026.');
    });

    it('replaces a rule category on the row the user changes', () => {
      save(1, 'food');
      saved(2, 'food');
      expect(cells(rows()[1])[2]).toContain('Food & Dining');
      expect(cells(rows()[1])[2]).toContain('Set by you');
    });

    it('shows why a save failed and keeps the list open to try again', () => {
      save(0, 'food');
      http
        .expectOne('/api/transactions/1')
        .flush(
          { detail: { code: 'unknown_category', message: "'food' is not a category in categories.yaml." } },
          { status: 400, statusText: 'Bad Request' },
        );
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('is not a category');
      expect(editor(0)).not.toBeNull();
      expect(cells(rows()[0])[2]).toContain('Uncategorised');
      http.expectNone('/api/transactions/1/similar');
    });

    it('does not offer anything when no row looks like it', () => {
      save(0, 'food');
      saved(1, 'food', similarRows([], { count: 0 }));
      expect(panel()).toBeNull();
    });

    it('still says the row was saved when the similar rows could not be looked up', () => {
      save(0, 'food');
      http.expectOne('/api/transactions/1').flush(txn({ id: 1, category_key: 'food', category_source: 'manual' }));
      http.expectOne('/api/transactions/1/similar').flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(live()).toContain('Set Food & Dining on the row of 05 Mar 2026.');
      expect(live()).toContain('Could not look for similar rows');
      expect(panel()).toBeNull();
    });

    describe('similar rows', () => {
      beforeEach(() => {
        save(0, 'food');
        saved(1, 'food', similarRows(others));
      });

      it('asks, and lists every row before anything is sent', () => {
        expect(panel()?.textContent).toContain('Also apply Food & Dining to 2 similar rows?');
        expect(panel()?.textContent).toContain('the same VPA testshop@ybl');
        const items = [...panel()!.querySelectorAll('li')].map((li) => li.textContent?.replace(/\s+/g, ' ') ?? '');
        expect(items.length).toBe(2);
        expect(items[0]).toContain('01 Feb 2026');
        expect(items[0]).toContain('UPI-TEST SHOP TWO-TESTSHOP@YBL-1-A');
        expect(items[0]).toContain('₹123.45');
        expect(items[0]).toContain('Refund');
        expect(items[1]).toContain('Uncategorised');
        expect(items[1]).toContain('Test Current');
        expect(checks().every((c) => c.checked)).toBe(true);
        http.expectNone((r) => r.url.endsWith('/similar/apply'));
      });

      it('names a match by name as a name', () => {
        save(1, 'refund');
        saved(2, 'refund', similarRows(others, { basis: 'name', match: 'Test Payee One' }));
        expect(panel()?.textContent).toContain('the same name Test Payee One');
      });

      it('sends exactly the confirmed rows and nothing else', () => {
        applyButton().click();
        const req = http.expectOne('/api/transactions/1/similar/apply');
        expect(req.request.body).toEqual({ category_key: 'food', transaction_ids: [10, 11] });
        req.flush({ changed: 2 });
        http.expectOne(FIRST).flush(page([txn({ id: 1 })]));
        fixture.detectChanges();
        expect(panel()).toBeNull();
        expect(live()).toContain('Set Food & Dining on 2 more rows.');
      });

      it('leaves out a row the user unticks, and the button counts what is ticked', () => {
        checks()[0].click();
        fixture.detectChanges();
        expect(applyButton().textContent).toContain('Apply to 1 row');
        applyButton().click();
        const req = http.expectOne('/api/transactions/1/similar/apply');
        expect(req.request.body).toEqual({ category_key: 'food', transaction_ids: [11] });
        req.flush({ changed: 1 });
        http.expectOne(FIRST).flush(page([txn({ id: 1 })]));
        fixture.detectChanges();
        expect(live()).toContain('Set Food & Dining on 1 more row.');
      });

      it('cannot apply with nothing ticked', () => {
        checks().forEach((c) => c.click());
        fixture.detectChanges();
        expect(applyButton().disabled).toBe(true);
      });

      it('applies to none when the user says only this row', () => {
        button('No, only this row')!.click();
        fixture.detectChanges();
        expect(panel()).toBeNull();
        http.expectNone((r) => r.url.endsWith('/similar/apply'));
        expect(cells(rows()[0])[2]).toContain('Food & Dining'); // the row itself stays saved
      });

      it('shows the API’s reason, and the list again, when the rows changed meanwhile', () => {
        applyButton().click();
        http
          .expectOne('/api/transactions/1/similar/apply')
          .flush(
            { detail: { code: 'rows_changed', message: 'The similar rows changed since you looked. Check the list again.' } },
            { status: 409, statusText: 'Conflict' },
          );
        http.expectOne('/api/transactions/1/similar').flush(similarRows([others[1]]));
        fixture.detectChanges();
        expect(panel()?.textContent).toContain('The similar rows changed since you looked');
        expect(panel()?.textContent).toContain('Also apply Food & Dining to 1 similar row?');
        expect(checks().length).toBe(1);
      });

      it('shows a plain reason for any other failure and keeps the list', () => {
        applyButton().click();
        http.expectOne('/api/transactions/1/similar/apply').flush('down', { status: 500, statusText: 'Server Error' });
        fixture.detectChanges();
        expect(panel()?.querySelector('[role="alert"]')?.textContent).toContain('did not work');
        expect(checks().length).toBe(2);
      });

      it('does not send twice while a request is out', () => {
        const apply = applyButton();
        apply.click();
        fixture.detectChanges();
        expect(apply.disabled).toBe(true);
        apply.click();
        http.expectOne('/api/transactions/1/similar/apply').flush({ changed: 2 });
        http.expectOne(FIRST).flush(page([txn({ id: 1 })]));
      });
    });
  });

  describe('transfer marks', () => {
    const mark = (row: HTMLElement) => row.querySelector('.transfer-mark');
    const noteText = () => root().querySelector('.transfer-note')?.textContent?.replace(/\s+/g, ' ') ?? '';

    it('says in words that a row is in a confirmed transfer, and links to the Transfers page', () => {
      show([txn({ id: 1, transfer_link_id: 5, transfer_status: 'confirmed' })]);
      expect(mark(rows()[0])?.textContent).toContain('Transfer: confirmed');
      expect(mark(rows()[0])?.textContent).toContain('left out of totals');
      expect(mark(rows()[0])?.querySelector('a')?.getAttribute('href')).toBe('/transfers?status=confirmed');
    });

    it('says a suggested transfer is not yet applied', () => {
      show([txn({ id: 1, transfer_link_id: 5, transfer_status: 'suggested' })]);
      expect(mark(rows()[0])?.textContent).toContain('Transfer: suggested');
      expect(mark(rows()[0])?.textContent).toContain('not yet applied');
      expect(mark(rows()[0])?.querySelector('a')?.getAttribute('href')).toBe('/transfers?status=suggested');
    });

    it('marks nothing on a row that is in no transfer', () => {
      show([txn({ id: 1 })]);
      expect(mark(rows()[0])).toBeNull();
      expect(root().querySelector('.transfer-note')).toBeNull();
    });

    it('says how many rows on the page are left out and how many are pending', () => {
      show([
        txn({ id: 1, transfer_link_id: 5, transfer_status: 'confirmed' }),
        txn({ id: 2, transfer_link_id: 5, transfer_status: 'confirmed' }),
        txn({ id: 3, transfer_link_id: 6, transfer_status: 'suggested' }),
        txn({ id: 4 }),
      ]);
      expect(noteText()).toContain('2 rows on this page are in confirmed transfers, left out of spending and income totals');
      expect(noteText()).toContain('1 row on this page is in a suggested transfer, not yet applied');
      // the pending ones first: they are what needs a decision
      expect(root().querySelector('.transfer-note a')?.getAttribute('href')).toBe('/transfers?status=suggested');
    });

    it('says nothing about suggestions when there are none', () => {
      show([txn({ id: 1, transfer_link_id: 5, transfer_status: 'confirmed' })]);
      expect(noteText()).toContain('1 row on this page is in a confirmed transfer, left out of spending and income totals');
      expect(noteText()).not.toContain('suggested');
      expect(root().querySelector('.transfer-note a')?.getAttribute('href')).toBe('/transfers?status=confirmed');
    });
  });

  describe('Link to my account', () => {
    const deposit = account({ id: 3, kind: 'deposit', bank: 'SBI', name: 'Test Deposit' });
    const mark = (row: HTMLElement) => row.querySelector('.transfer-mark');
    const panel = () => root().querySelector('section[aria-label="Link to my account"]') as HTMLElement | null;
    const picker = () => field('Your account');
    const notice = () => root().querySelector('.notice')?.textContent?.trim() ?? '';
    const openPanel = () => {
      button('Link to my account')!.click();
      fixture.detectChanges();
    };
    const pick = (value: string) => {
      picker().value = value;
      picker().dispatchEvent(new Event('change'));
      fixture.detectChanges();
    };
    const confirmed = (over: Partial<TransferLink> = {}) =>
      link({ id: 7, status: 'confirmed', source: 'manual', score: null, reasons: [], ...over });

    beforeEach(() => show([txn({ id: 1, account_id: 1 })], { accounts: [account(), deposit] }));

    it('offers the button on a row with no transfer, and only there', () => {
      expect(button('Link to my account')).toBeDefined();
      expect(button('Link to my account')!.getAttribute('aria-label')).toBe('Link the 05 Mar 2026 row to my account');
    });

    it('is not offered on a row already in a suggested or confirmed transfer', () => {
      fixture.destroy();
      fixture = TestBed.createComponent(Transactions);
      fixture.detectChanges();
      show(
        [
          txn({ id: 1, transfer_link_id: 5, transfer_status: 'suggested' }),
          txn({ id: 2, transfer_link_id: 6, transfer_status: 'confirmed' }),
        ],
        { accounts: [account(), deposit] },
      );
      expect(button('Link to my account')).toBeUndefined();
    });

    it('opens a panel that lists the other accounts and sends nothing yet', () => {
      openPanel();
      expect(panel()).not.toBeNull();
      const options = [...picker().querySelectorAll('option')].map((o) => o.textContent?.trim());
      expect(options).toEqual(['Choose an account', 'Test Deposit']); // not the row’s own account
      expect(panel()?.textContent).toContain('Nothing is linked until you choose Link');
      http.expectNone('/api/transfers');
    });

    it('cannot link until an account is chosen', () => {
      openPanel();
      expect(button('Link')!.disabled).toBe(true);
      button('Link')!.click();
      http.expectNone('/api/transfers');
    });

    it('links the row to the chosen account, marks it confirmed, and says so', () => {
      openPanel();
      pick('3');
      button('Link')!.click();
      const req = http.expectOne('/api/transfers');
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual({ transaction_id: 1, account_id: 3 });
      req.flush(confirmed(), { status: 201, statusText: 'Created' });
      fixture.detectChanges();
      expect(panel()).toBeNull();
      expect(mark(rows()[0])?.textContent).toContain('Transfer: confirmed');
      expect(button('Link to my account')).toBeUndefined();
      expect(notice()).toContain('Linked the 05 Mar 2026 row to Test Deposit.');
      expect(notice()).toContain('left out of spending and income totals');
    });

    it('undoes the link, which removes it, and clears the mark', () => {
      openPanel();
      pick('3');
      button('Link')!.click();
      http.expectOne('/api/transfers').flush(confirmed());
      fixture.detectChanges();
      button('Undo')!.click();
      const req = http.expectOne('/api/transfers/7/unlink');
      expect(req.request.method).toBe('POST');
      req.flush({ link: null });
      fixture.detectChanges();
      expect(mark(rows()[0])).toBeNull();
      expect(button('Link to my account')).toBeDefined();
      expect(button('Undo')).toBeUndefined();
      expect(notice()).toContain('Link removed.');
    });

    it('says so, and reloads, when the undo is refused', () => {
      openPanel();
      pick('3');
      button('Link')!.click();
      http.expectOne('/api/transfers').flush(confirmed());
      fixture.detectChanges();
      button('Undo')!.click();
      http
        .expectOne('/api/transfers/7/unlink')
        .flush(
          { detail: { code: 'transfer_not_found', message: 'That transfer no longer exists.' } },
          { status: 404, statusText: 'Not Found' },
        );
      http.expectOne(FIRST).flush(page([txn({ id: 1 })]));
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('That transfer no longer exists.');
    });

    it('keeps the panel and shows the API’s reason when the row is already linked, then reloads the rows', () => {
      openPanel();
      pick('3');
      button('Link')!.click();
      http
        .expectOne('/api/transfers')
        .flush(
          {
            detail: {
              code: 'already_linked',
              message: 'That row already has a suggested transfer. Confirm or reject it first.',
            },
          },
          { status: 409, statusText: 'Conflict' },
        );
      http.expectOne(FIRST).flush(page([txn({ id: 1, transfer_link_id: 5, transfer_status: 'suggested' })]));
      fixture.detectChanges();
      expect(panel()?.querySelector('[role="alert"]')?.textContent).toContain('already has a suggested transfer');
      expect(mark(rows()[0])?.textContent).toContain('Transfer: suggested');
    });

    it('shows a plain reason for any other failure and keeps the choice', () => {
      openPanel();
      pick('3');
      button('Link')!.click();
      http.expectOne('/api/transfers').flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(panel()?.querySelector('[role="alert"]')?.textContent).toContain('did not work');
      expect(picker().value).toBe('3');
      expect(button('Link')!.disabled).toBe(false);
    });

    it('does not send twice while a request is out', () => {
      openPanel();
      pick('3');
      const send = button('Link')!;
      send.click();
      fixture.detectChanges();
      expect(send.disabled).toBe(true);
      send.click();
      http.expectOne('/api/transfers').flush(confirmed());
    });

    it('closes on Cancel without sending anything', () => {
      openPanel();
      pick('3');
      button('Cancel')!.click();
      fixture.detectChanges();
      expect(panel()).toBeNull();
      http.expectNone('/api/transfers');
    });

    it('creates a new account with the account form and selects it, but does not link', () => {
      openPanel();
      button('Add an account')!.click();
      fixture.detectChanges();
      const typeSelect = field('Type');
      typeSelect.value = 'cash';
      typeSelect.dispatchEvent(new Event('change'));
      const name = field('Name');
      name.value = 'Test Cash';
      name.dispatchEvent(new Event('input'));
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
      expect(panel()).not.toBeNull();
      http.expectNone('/api/transfers'); // choosing it is not linking to it
    });

    it('shows the reason when the account cannot be created, and keeps the form open', () => {
      openPanel();
      button('Add an account')!.click();
      fixture.detectChanges();
      const name = field('Name');
      name.value = 'Test Cash';
      name.dispatchEvent(new Event('input'));
      root().querySelector('form')!.dispatchEvent(new Event('submit', { cancelable: true }));
      http.expectOne('/api/accounts').flush({ detail: 'That name is already used.' }, { status: 409, statusText: 'Conflict' });
      fixture.detectChanges();
      expect(root().querySelector('form [role="alert"]')?.textContent).toContain('That name is already used.');
    });
  });

  describe('Link to a row', () => {
    const current = account({ id: 2, name: 'Test Current', kind: 'current' });
    const mate = (over: Partial<Transaction> = {}) =>
      txn({ id: 20, account_id: 2, direction: 'credit', amount_paise: 12_345, txn_date: '2026-03-06', narration: 'IMPS-TEST CREDIT ROW', ...over });
    const manual = () => link({ id: 7, status: 'confirmed', source: 'manual', score: null, reasons: [] });
    const panel = () => root().querySelector('section[aria-label="Link to my account"]') as HTMLElement | null;
    const mode = (value: 'account' | 'row') => root().querySelector<HTMLInputElement>(`input[name="link-mode"][value="${value}"]`)!;
    const radios = () => [...root().querySelectorAll<HTMLInputElement>('input[name="link-row"]')];
    const notice = () => root().querySelector('.notice')?.textContent?.trim() ?? '';
    const CANDIDATES = '/api/transactions/1/link-candidates';

    // Opens the panel and switches to the row choice; the candidates are answered by the caller.
    function openRows() {
      button('Link to my account')!.click();
      fixture.detectChanges();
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

    beforeEach(() => show([txn({ id: 1 })], { accounts: [account(), current] }));

    it('offers an account or a row, with the account chosen first, and asks for nothing yet', () => {
      button('Link to my account')!.click();
      fixture.detectChanges();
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

    it('lists each candidate with its date, account, narration and amount, none chosen', () => {
      openRows();
      answer([mate(), mate({ id: 21, txn_date: '2026-04-20', narration: 'IMPS-TEST CREDIT TWO' })]);
      const items = [...panel()!.querySelectorAll('ul.candidates li')].map((li) => li.textContent?.replace(/\s+/g, ' ').trim());
      expect(items.length).toBe(2);
      expect(items[0]).toContain('06 Mar 2026');
      expect(items[0]).toContain('Test Current');
      expect(items[0]).toContain('IMPS-TEST CREDIT ROW');
      expect(items[0]).toContain('₹123.45');
      expect(items[0]).toContain('Cr');
      expect(radios().some((r) => r.checked)).toBe(false);
      expect(button('Link')!.disabled).toBe(true);
    });

    it('says when only the nearest are shown out of how many fit', () => {
      openRows();
      answer([mate()], 60);
      expect(panel()?.textContent).toContain('Showing the 1 nearest in date of 60');
    });

    it('says what to do when no row fits', () => {
      openRows();
      answer([]);
      expect(panel()?.textContent).toContain('No row in another account has the same amount on the other side');
      expect(radios().length).toBe(0);
      expect(button('Link')!.disabled).toBe(true);
    });

    it('shows a plain error with a retry when the candidates cannot be loaded', () => {
      openRows();
      http.expectOne(CANDIDATES).flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(panel()?.querySelector('[role="alert"]')?.textContent).toContain('Could not load');
      [...panel()!.querySelectorAll('button')].find((b) => b.textContent?.trim() === 'Retry')!.click();
      answer([mate()]);
      expect(radios().length).toBe(1);
    });

    it('links the two rows, marks the row, and says which rows', () => {
      openRows();
      answer([mate()]);
      pickRow(20);
      button('Link')!.click();
      const req = http.expectOne('/api/transfers');
      expect(req.request.body).toEqual({ transaction_id: 1, other_transaction_id: 20 });
      req.flush(manual(), { status: 201, statusText: 'Created' });
      fixture.detectChanges();
      expect(panel()).toBeNull();
      expect(rows()[0].querySelector('.transfer-mark')?.textContent).toContain('Transfer: confirmed');
      expect(notice()).toContain('Linked the 05 Mar 2026 row to the 06 Mar 2026 row in Test Current.');
      expect(notice()).toContain('left out of spending and income totals');
    });

    it('marks both rows when both are on the page, and one undo clears both', () => {
      fixture.destroy();
      fixture = TestBed.createComponent(Transactions);
      fixture.detectChanges();
      show([txn({ id: 1 }), mate()], { accounts: [account(), current] });
      button('Link to my account')!.click();
      fixture.detectChanges();
      mode('row').click();
      fixture.detectChanges();
      answer([mate()]);
      pickRow(20);
      button('Link')!.click();
      http.expectOne('/api/transfers').flush(manual());
      fixture.detectChanges();
      expect(rows().every((r) => r.querySelector('.transfer-mark') !== null)).toBe(true);
      button('Undo')!.click();
      http.expectOne('/api/transfers/7/unlink').flush({ link: null });
      fixture.detectChanges();
      expect(rows().every((r) => r.querySelector('.transfer-mark') === null)).toBe(true);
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
      http.expectOne(FIRST).flush(page([txn({ id: 1 })]));
      answer([]);
      expect(panel()?.querySelector('[role="alert"]')?.textContent).toContain('already in a confirmed transfer');
      expect(radios().length).toBe(0); // the row it was about is gone from the list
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
      expect(panel()?.querySelector('[role="alert"]')?.textContent).toContain('same amount');
      expect(radios().length).toBe(1);
      expect(radios()[0].checked).toBe(true);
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
