import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { Account } from '../../models/account';
import { Category } from '../../models/category';
import { Transaction } from '../../models/transaction';
import { account } from '../../testing/account-fixture';
import { category, page, txn } from '../../testing/transaction-fixture';
import { Transactions } from './transactions';
import { ImportLauncher } from '../../shared/open-import';

// The page opens with no dates chosen: every row, newest first.
const FIRST = '/api/transactions?limit=50&offset=0';
const REVIEW = '/api/transactions?limit=1&offset=0&kind=review';
const SEPTEMBER = 'date_from=2026-09-01&date_to=2026-09-30';

// The page is the range, the chips and the filters over the shared list. The list's own behaviour (rows, marks,
// paging, the details dialog) is in tx-list.spec.ts and tx-detail.spec.ts.
describe('Transactions page', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<Transactions>;

  beforeEach(async () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date(2026, 9, 27, 12));
    await TestBed.configureTestingModule({
      imports: [Transactions],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(Transactions);
    fixture.detectChanges();
  });

  afterEach(() => {
    vi.useRealTimers();
    TestBed.inject(Dialog).closeAll();
    http.verify();
  });

  const root = () => fixture.nativeElement as HTMLElement;
  const text = () => root().textContent?.replace(/\s+/g, ' ') ?? '';
  const rows = () => [...root().querySelectorAll('.list .row')] as HTMLElement[];
  const button = (label: string) =>
    [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === label);
  const chip = (label: string) =>
    [...root().querySelectorAll<HTMLButtonElement>('.chips button')].find((b) =>
      b.textContent?.trim().startsWith(label),
    )!;
  const pressed = () =>
    [...root().querySelectorAll('.chips button[aria-pressed="true"]')].map((b) =>
      b.childNodes[0].textContent?.trim(),
    );
  const field = (label: string) =>
    root().querySelector<HTMLInputElement & HTMLSelectElement>(`[aria-label="${label}"]`)!;

  function choose(label: string, value: string) {
    const el = field(label);
    el.value = value;
    el.dispatchEvent(new Event('change'));
    fixture.detectChanges();
  }

  // The page asks for the accounts, the categories, the first page and how many rows need a look.
  function show(
    items: Transaction[],
    over: { total?: number; accounts?: Account[]; categories?: Category[]; review?: number } = {},
  ) {
    http.expectOne('/api/accounts').flush(over.accounts ?? [account()]);
    http.expectOne('/api/categories').flush(over.categories ?? [category()]);
    http.expectOne(FIRST).flush(page(items, { total: over.total ?? items.length }));
    http.expectOne(REVIEW).flush(page([], { total: over.review ?? 0 }));
    fixture.detectChanges();
  }

  describe('the page', () => {
    it('has a heading with an info button that says what the page is for, in place of a lede', () => {
      show([txn()]);
      expect(root().querySelector('h1')?.textContent).toBe('Transactions');
      expect(root().querySelector('.lede')).toBeNull();
      const info = root().querySelector<HTMLButtonElement>('app-info button')!;
      expect(info.getAttribute('aria-label')).toBe('About Transactions');
      info.click();
      fixture.detectChanges();
      expect(document.querySelector('.cdk-overlay-container')?.textContent).toContain(
        'Every row from your bank statements',
      );
    });

    it('shows the list under the filters: payee, category, account and amount', () => {
      show([txn()]);
      const heads = [...root().querySelectorAll('.txhead span')].map((h) => h.textContent?.trim());
      expect(heads).toEqual(['', 'Payee', 'Category', 'Account', 'Amount']);
      expect(rows().length).toBe(1);
    });

    it('says it is loading, then offers an import when there are no rows at all', () => {
      expect(root().querySelector('[role="status"]')?.textContent).toContain('Loading');
      show([]);
      expect(text()).toContain('No transactions yet');
      expect(text()).not.toContain('these dates');
      const opens = vi.spyOn(TestBed.inject(ImportLauncher), 'open').mockResolvedValue();
      [...root().querySelectorAll('button')]
        .find((b) => b.textContent?.trim() === 'Import a statement')!
        .click();
      expect(opens).toHaveBeenCalled();
    });

    it('shows a plain error with a working retry', () => {
      http.expectOne('/api/accounts').flush([account()]);
      http.expectOne('/api/categories').flush([]);
      http.expectOne(REVIEW).flush(page([], { total: 0 }));
      http.expectOne(FIRST).flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')?.textContent).toContain(
        'Could not load the transactions',
      );
      button('Retry')!.click();
      http.expectOne(FIRST).flush(page([txn()]));
      fixture.detectChanges();
      expect(rows().length).toBe(1);
    });
  });

  describe('the date range', () => {
    beforeEach(() => show([txn()]));

    it('opens on All dates, with no dates asked for', () => {
      expect(root().querySelector('[data-label]')?.textContent?.trim()).toBe('All dates');
      expect(root().querySelector('[data-preset]')?.textContent?.trim()).toBe('');
    });

    it('has no arrows while no dates are chosen', () => {
      expect(root().querySelector<HTMLButtonElement>('[data-prev]')!.disabled).toBe(true);
      expect(root().querySelector<HTMLButtonElement>('[data-next]')!.disabled).toBe(true);
    });

    describe('once a range is picked', () => {
      async function pick(label: string) {
        root().querySelector<HTMLButtonElement>('[data-open]')!.click();
        fixture.detectChanges();
        [...document.querySelectorAll<HTMLElement>('.picker .presets button')]
          .find((r) => r.textContent?.includes(label))!
          .click();
        fixture.detectChanges();
        await fixture.whenStable();
      }

      const answerSeptember = () => {
        http.expectOne(`${FIRST}&${SEPTEMBER}`).flush(page([txn()]));
        http
          .expectOne(`/api/transactions?limit=1&offset=0&${SEPTEMBER}&kind=review`)
          .flush(page([], { total: 0 }));
        fixture.detectChanges();
      };

      it('asks for it, for the rows and for the review count, and writes it to the address', async () => {
        await pick('Last month');
        answerSeptember();
        expect(root().querySelector('[data-label]')?.textContent?.trim()).toBe('Sep 2026');
        expect(TestBed.inject(Router).url).toBe('/?from=2026-09-01&to=2026-09-30');
      });

      it('goes to the month before with the arrow', async () => {
        await pick('Last month');
        answerSeptember();
        root().querySelector<HTMLButtonElement>('[data-prev]')!.click();
        fixture.detectChanges();
        http.expectOne(`${FIRST}&date_from=2026-08-01&date_to=2026-08-31`).flush(page([txn()]));
        http
          .expectOne(
            '/api/transactions?limit=1&offset=0&date_from=2026-08-01&date_to=2026-08-31&kind=review',
          )
          .flush(page([], { total: 0 }));
        fixture.detectChanges();
        expect(root().querySelector('[data-label]')?.textContent?.trim()).toBe('Aug 2026');
      });

      it('can be taken off with All dates in the picker', async () => {
        await pick('Last month');
        answerSeptember();
        await pick('All dates');
        http.expectOne(FIRST).flush(page([txn()]));
        http.expectOne(REVIEW).flush(page([], { total: 0 }));
        fixture.detectChanges();
        expect(root().querySelector('[data-label]')?.textContent?.trim()).toBe('All dates');
        expect(TestBed.inject(Router).url).toBe('/');
      });
    });
  });

  describe('the chips', () => {
    beforeEach(() => show([txn()], { review: 12 }));

    it('are All, Spends, Income, Investments, Transfers and Review, with All on', () => {
      const labels = [...root().querySelectorAll('.chips button')].map((b) =>
        b.textContent?.trim(),
      );
      expect(labels).toEqual(['All', 'Spends', 'Income', 'Investments', 'Transfers', 'Review 12']);
      expect(pressed()).toEqual(['All']);
      expect(root().querySelector('.chips')?.getAttribute('aria-label')).toBe('Show');
    });

    it('count the rows that need a look on the Review chip only', () => {
      expect(chip('Review').querySelector('.cnt')?.textContent?.trim()).toBe('12');
      expect(root().querySelectorAll('.chips .cnt').length).toBe(1);
    });

    it.each([
      ['Spends', 'spend'],
      ['Income', 'income'],
      ['Investments', 'invest'],
      ['Transfers', 'transfer'],
      ['Review', 'review'],
    ])('%s asks for the %s rows and is the one on', (label, kind) => {
      chip(label).click();
      fixture.detectChanges();
      http.expectOne(`/api/transactions?limit=50&offset=0&kind=${kind}`).flush(page([txn()]));
      fixture.detectChanges();
      expect(pressed()).toEqual([label]);
    });

    it('All asks for every kind again', () => {
      chip('Spends').click();
      fixture.detectChanges();
      http.expectOne(`/api/transactions?limit=50&offset=0&kind=spend`).flush(page([txn()]));
      chip('All').click();
      fixture.detectChanges();
      http.expectOne(FIRST).flush(page([txn()]));
      fixture.detectChanges();
      expect(pressed()).toEqual(['All']);
    });

    it('keep the review count when another chip is chosen', () => {
      chip('Income').click();
      fixture.detectChanges();
      http.expectOne(`/api/transactions?limit=50&offset=0&kind=income`).flush(page([txn()]));
      http.expectNone(REVIEW);
      expect(chip('Review').querySelector('.cnt')?.textContent?.trim()).toBe('12');
    });

    it('count again after a row in the list is changed', () => {
      rows()[0].click();
      fixture.detectChanges();
      http.expectOne('/api/people').flush({ items: [] });
      http
        .match((r) => r.url.startsWith('/api/people/row-suggestions'))
        .forEach((r) => r.flush({ items: [] }));
      const pick = document.querySelector<HTMLSelectElement>('[data-category-select]')!;
      pick.value = 'food';
      pick.dispatchEvent(new Event('change'));
      http
        .expectOne((r) => r.method === 'PATCH')
        .flush(txn({ category_key: 'food', category_source: 'manual' }));
      http
        .expectOne((r) => r.url.endsWith('/similar'))
        .flush({ basis: null, match: null, count: 0, items: [] });
      http.expectOne(REVIEW).flush(page([], { total: 11 }));
      fixture.detectChanges();
      expect(chip('Review').querySelector('.cnt')?.textContent?.trim()).toBe('11');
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
      const labels = (name: string) =>
        [...field(name).querySelectorAll('option')].map((o) => o.textContent?.trim());
      expect(labels('Account')).toEqual(['All accounts', 'Test Savings', 'Test Current']);
      expect(labels('Category')).toEqual(['All categories', 'Untagged', 'Food & Dining', 'Refund']);
    });

    it('asks for one account, keeping the range, and counts the review rows of that account', () => {
      choose('Account', '2');
      http.expectOne(`/api/transactions?limit=50&offset=0&account_id=2`).flush(page([txn()]));
      http.expectOne(`/api/transactions?limit=1&offset=0&account_id=2&kind=review`).flush(page([]));
    });

    it('keeps the review count of the account chosen last when the earlier answer comes after it', () => {
      choose('Account', '2');
      choose('Account', '1');
      const counts = http.match((r) => r.params.get('kind') === 'review');
      expect(counts.length).toBe(2);
      expect(counts[0].cancelled).toBe(true);
      counts[1].flush(page([], { total: 3 }));
      http.match((r) => r.params.get('kind') !== 'review').forEach((r) => !r.cancelled && r.flush(page([txn()])));
      fixture.detectChanges();
      expect(root().querySelector('.cnt')?.textContent?.trim()).toBe('3');
    });

    it('leaves the account column out of the rows once an account is chosen', () => {
      expect(rows()[0].textContent).toContain('Test Savings');
      choose('Account', '1');
      http.expectOne(`/api/transactions?limit=50&offset=0&account_id=1`).flush(page([txn()]));
      http.expectOne(`/api/transactions?limit=1&offset=0&account_id=1&kind=review`).flush(page([]));
      fixture.detectChanges();
      expect(rows()[0].textContent).not.toContain('Test Savings');
    });

    it('asks for a category', () => {
      choose('Category', 'refund');
      http.expectOne(`/api/transactions?limit=50&offset=0&category=refund`).flush(page([txn()]));
    });

    it('asks for uncategorised rows with their own parameter', () => {
      choose('Category', '@uncategorised');
      http.expectOne(`/api/transactions?limit=50&offset=0&uncategorised=true`).flush(page([txn()]));
    });

    it('has no From and To boxes, flagged box or transfer list: the range and the chips do that', () => {
      expect(root().querySelector('input[type="date"]')).toBeNull();
      expect(root().querySelector('input[type="checkbox"]')).toBeNull();
      expect([...root().querySelectorAll('label')].map((l) => l.textContent?.trim())).not.toContain(
        'Transfers',
      );
    });

    it('shows a clear button only while a filter is on, and clears them all', () => {
      expect(button('Clear filters')).toBeUndefined();
      choose('Category', 'refund');
      http.expectOne(`${FIRST}&category=refund`).flush(page([txn()]));
      chip('Spends').click();
      fixture.detectChanges();
      http.expectOne(`${FIRST}&category=refund&kind=spend`).flush(page([txn()]));
      fixture.detectChanges();
      button('Clear filters')!.click();
      fixture.detectChanges();
      http.expectOne(FIRST).flush(page([txn()]));
      fixture.detectChanges();
      expect(field('Category').value).toBe('');
      expect(pressed()).toEqual(['All']);
      expect(button('Clear filters')).toBeUndefined();
    });

    it('counts the dates as a filter: Clear filters shows for them alone and takes them off', async () => {
      root().querySelector<HTMLButtonElement>('[data-open]')!.click();
      fixture.detectChanges();
      [...document.querySelectorAll<HTMLElement>('.picker .presets button')]
        .find((r) => r.textContent?.includes('Last month'))!
        .click();
      fixture.detectChanges();
      await fixture.whenStable();
      http.expectOne(`${FIRST}&${SEPTEMBER}`).flush(page([txn()]));
      http.expectOne(`/api/transactions?limit=1&offset=0&${SEPTEMBER}&kind=review`).flush(page([]));
      fixture.detectChanges();
      button('Clear filters')!.click();
      fixture.detectChanges();
      http.expectOne(FIRST).flush(page([txn()]));
      http.expectOne(REVIEW).flush(page([]));
      fixture.detectChanges();
      expect(root().querySelector('[data-label]')?.textContent?.trim()).toBe('All dates');
      expect(button('Clear filters')).toBeUndefined();
    });

    it('keeps Clear filters with the category pill in the filters panel, so they wrap together', () => {
      choose('Category', 'refund');
      http.expectOne(`/api/transactions?limit=50&offset=0&category=refund`).flush(page([txn()]));
      fixture.detectChanges();
      const panel = root().querySelector('.fpanel')!;
      expect(panel.querySelector('.active-filter')).not.toBeNull();
      expect(panel.lastElementChild?.textContent?.trim()).toBe('Clear filters');
    });

    it('counts a chip as a filter: an empty result says no rows match', () => {
      chip('Transfers').click();
      fixture.detectChanges();
      http.expectOne(`/api/transactions?limit=50&offset=0&kind=transfer`).flush(page([]));
      fixture.detectChanges();
      expect(text()).toContain('No transactions match these filters');
      expect(button('Clear filters')).toBeDefined();
    });

    it('says no rows match, not that there are none, and offers to clear the filters', () => {
      choose('Category', 'refund');
      http.expectOne(`/api/transactions?limit=50&offset=0&category=refund`).flush(page([]));
      fixture.detectChanges();
      expect(text()).toContain('No transactions match these filters');
      expect(text()).not.toContain('No transactions yet');
      expect(root().querySelector('.list')).toBeNull();
      expect(root().querySelector('.active-filter')).not.toBeNull(); // the filters stay, so they can be changed
      button('Clear filters')!.click();
      fixture.detectChanges();
      http.expectOne(FIRST).flush(page([txn()]));
      fixture.detectChanges();
      expect(rows().length).toBe(1);
    });

    describe('the category as a pill', () => {
      const pill = () => root().querySelector<HTMLElement>('.active-filter');
      const remove = () => root().querySelector<HTMLButtonElement>('.active-filter button')!;

      it('is a pill with a remove button in place of the list once a category is chosen', () => {
        expect(pill()).toBeNull();
        choose('Category', 'refund');
        http.expectOne(`/api/transactions?limit=50&offset=0&category=refund`).flush(page([txn()]));
        fixture.detectChanges();
        expect(pill()?.textContent?.trim()).toBe('Category: Refund');
        expect(remove().getAttribute('aria-label')).toBe('Remove the category filter');
        expect(root().querySelector('select[aria-label="Category"]')).toBeNull();
      });

      it('names the rows with no category as Untagged', () => {
        choose('Category', '@uncategorised');
        http
          .expectOne(`/api/transactions?limit=50&offset=0&uncategorised=true`)
          .flush(page([txn()]));
        fixture.detectChanges();
        expect(pill()?.textContent?.trim()).toBe('Category: Untagged');
      });

      it('goes when removed: every category again, and the list is asked for once more', () => {
        choose('Category', 'refund');
        http.expectOne(`/api/transactions?limit=50&offset=0&category=refund`).flush(page([txn()]));
        fixture.detectChanges();
        remove().click();
        fixture.detectChanges();
        http.expectOne(FIRST).flush(page([txn()]));
        fixture.detectChanges();
        expect(pill()).toBeNull();
        expect(field('Category').value).toBe('');
        expect(TestBed.inject(Router).url).not.toContain('category');
      });

      it('gives focus to the remove button when it appears, and back to the list when it goes', async () => {
        document.body.appendChild(root());
        choose('Category', 'refund');
        http.expectOne(`/api/transactions?limit=50&offset=0&category=refund`).flush(page([txn()]));
        fixture.detectChanges();
        await fixture.whenStable();
        expect(document.activeElement).toBe(remove());
        remove().click();
        fixture.detectChanges();
        http.expectOne(FIRST).flush(page([txn()]));
        fixture.detectChanges();
        await fixture.whenStable();
        // The list is drawn as a button after the select, and takes the focus for it.
        expect(document.activeElement).toBe(field('Category').nextElementSibling);
        root().remove();
      });
    });

    it('keeps the filters when it shows more rows', () => {
      choose('Category', 'refund');
      http
        .expectOne(`/api/transactions?limit=50&offset=0&category=refund`)
        .flush(page([txn()], { total: 120 }));
      fixture.detectChanges();
      button('Show 50 more')!.click();
      http
        .expectOne(`/api/transactions?limit=50&offset=1&category=refund`)
        .flush(page([txn({ id: 51 })], { total: 120, offset: 1 }));
    });
  });
});
