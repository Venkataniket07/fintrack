import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { account } from '../../testing/account-fixture';
import { flat } from '../../testing/dialog-helpers';
import { category, page, txn } from '../../testing/transaction-fixture';
import { UNCATEGORISED } from '../../transactions.service';
import { Transactions } from './transactions';

// The Dashboard opens this page with the range, the kind and the category in the address, so the rows are the ones
// behind the line that was clicked.
describe('Transactions page filters from the address', () => {
  let http: HttpTestingController;
  let harness: RouterTestingHarness;

  beforeEach(async () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date(2026, 9, 27, 12));
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: 'transactions', component: Transactions }]),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
    http = TestBed.inject(HttpTestingController);
    harness = await RouterTestingHarness.create();
  });

  afterEach(() => {
    vi.useRealTimers();
    TestBed.inject(Dialog).closeAll();
    http.verify();
  });

  const root = () => harness.routeNativeElement as HTMLElement;
  const rows = (want: Record<string, string | null>) =>
    http.expectOne(
      (r) =>
        r.url === '/api/transactions' &&
        r.params.get('limit') === '50' &&
        Object.entries(want).every(([k, v]) => r.params.get(k) === v),
    );
  const pressed = () =>
    [...root().querySelectorAll<HTMLElement>('.chips .chip[aria-pressed="true"]')].map((c) =>
      (c.firstChild?.textContent ?? '').trim(),
    );
  const select = (name: string) =>
    root().querySelector<HTMLSelectElement>(`select[aria-label="${name}"]`)!;
  const url = () => TestBed.inject(Router).url;

  async function openWith(address: string) {
    await harness.navigateByUrl(address);
    http.expectOne('/api/accounts').flush([account()]);
    http.expectOne('/api/categories').flush([category({ key: 'groceries', label: 'Groceries' })]);
    http.expectOne((r) => r.params.get('kind') === 'review').flush(page([], { total: 0 }));
  }

  it('asks for the kind, the category and the range in the address, and shows them chosen', async () => {
    await openWith('/transactions?from=2026-09-01&to=2026-09-30&kind=spend&category=groceries');
    rows({
      date_from: '2026-09-01',
      date_to: '2026-09-30',
      kind: 'spend',
      category: 'groceries',
    }).flush(page([txn()]));
    harness.detectChanges();
    expect(pressed()).toEqual(['Spends']);
    expect(flat(root().querySelector('.active-filter'))).toBe('Category: Groceries');
    expect(root().querySelectorAll('.list .row').length).toBe(1);
    expect(root().textContent).toContain('Sep 2026');
  });

  it('takes untagged from the address as the rows with no category', async () => {
    await openWith(`/transactions?kind=spend&category=${encodeURIComponent(UNCATEGORISED)}`);
    rows({ kind: 'spend', uncategorised: 'true' }).flush(page([txn()]));
    harness.detectChanges();
    expect(flat(root().querySelector('.active-filter'))).toBe('Category: Untagged');
  });

  it('asks for the account in the address, and writes the account chosen back to it', async () => {
    await openWith('/transactions?account=1&kind=spend');
    rows({ account_id: '1', kind: 'spend' }).flush(page([txn()]));
    harness.detectChanges();
    expect(select('Account').value).toBe('1');
    select('Account').value = '';
    select('Account').dispatchEvent(new Event('change'));
    harness.detectChanges();
    rows({ account_id: null, kind: 'spend' }).flush(page([txn()]));
    http.match((r) => r.params.get('kind') === 'review').forEach((r) => r.flush(page([], { total: 0 })));
    await vi.waitFor(() => expect(url()).not.toContain('account='));
  });

  it('ignores an account in the address that is not a number', async () => {
    await openWith('/transactions?account=abc');
    rows({ account_id: null }).flush(page([txn()]));
  });

  it('opens on no dates and every kind when the address says nothing', async () => {
    await openWith('/transactions');
    rows({ date_from: null, date_to: null, kind: null, category: null }).flush(page([txn()]));
    harness.detectChanges();
    expect(pressed()).toEqual(['All']);
    expect(root().querySelector('[data-label]')?.textContent?.trim()).toBe('All dates');
  });

  it('leaves the dates empty for a link that carries none', async () => {
    await openWith('/transactions?kind=spend&category=groceries');
    rows({ date_from: null, date_to: null, kind: 'spend', category: 'groceries' }).flush(page([txn()]));
  });

  it('ignores a range that is backwards, over a year or after today, and a kind it does not know', async () => {
    await openWith('/transactions?from=2026-09-30&to=2026-09-01&kind=everything');
    rows({ date_from: null, date_to: null, kind: null }).flush(page([txn()]));
  });

  it('ignores a range that ends after today', async () => {
    await openWith('/transactions?from=2026-10-01&to=2026-12-31');
    rows({ date_from: null, date_to: null }).flush(page([txn()]));
  });

  it('asks again when the address changes while the page is open', async () => {
    await openWith('/transactions?kind=spend&category=groceries');
    rows({ kind: 'spend', category: 'groceries' }).flush(page([txn()]));
    await harness.navigateByUrl('/transactions?kind=income');
    rows({ kind: 'income', category: 'groceries' }).flush(page([txn()]));
    harness.detectChanges();
    expect(pressed()).toEqual(['Income']);
  });

  it('does not take the kind back from the address while a search is typed', async () => {
    await openWith('/transactions?kind=spend');
    rows({ kind: 'spend' }).flush(page([txn()]));
    root().querySelectorAll<HTMLButtonElement>('.chips .chip')[2].click(); // Income
    harness.detectChanges();
    await harness.fixture.whenStable();
    rows({ kind: 'income' }).flush(page([txn()]));
    await harness.navigateByUrl('/transactions?q=chai');
    rows({ kind: 'income', q: 'chai' }).flush(page([txn()]));
    harness.detectChanges();
    expect(pressed()).toEqual(['Income']);
  });

  describe('when the page changes a filter, the address says so, so a reload shows what is on screen', () => {
    beforeEach(async () => {
      await openWith('/transactions?from=2026-09-01&to=2026-09-30&kind=spend&category=groceries');
      rows({ kind: 'spend', category: 'groceries' }).flush(page([txn()]));
    });

    async function settled() {
      harness.detectChanges();
      await harness.fixture.whenStable();
    }

    it('writes the chip chosen, and takes the kind out for All', async () => {
      root().querySelectorAll<HTMLButtonElement>('.chips .chip')[2].click(); // Income
      await settled();
      rows({ kind: 'income', category: 'groceries' }).flush(page([txn()]));
      expect(url()).toBe(
        '/transactions?from=2026-09-01&to=2026-09-30&kind=income&category=groceries',
      );
      root().querySelectorAll<HTMLButtonElement>('.chips .chip')[0].click(); // All
      await settled();
      rows({ kind: null, category: 'groceries' }).flush(page([txn()]));
      expect(url()).toBe('/transactions?from=2026-09-01&to=2026-09-30&category=groceries');
    });

    it('takes the category out when its pill is removed, and writes the one chosen from the list after it', async () => {
      root().querySelector<HTMLButtonElement>('.active-filter button')!.click();
      await settled();
      rows({ kind: 'spend', category: null }).flush(page([txn()]));
      expect(url()).toBe('/transactions?from=2026-09-01&to=2026-09-30&kind=spend');
      const list = root().querySelector<HTMLSelectElement>('select[aria-label="Category"]')!;
      list.value = UNCATEGORISED;
      list.dispatchEvent(new Event('change'));
      await settled();
      rows({ kind: 'spend', uncategorised: 'true' }).flush(page([txn()]));
      expect(url()).toContain(`category=${UNCATEGORISED}`);
    });
  });

  it('Clear filters takes every filter out of the address', async () => {
    await openWith('/transactions?kind=spend&category=groceries&q=chai');
    rows({ kind: 'spend', category: 'groceries', q: 'chai' }).flush(page([txn()]));
    harness.detectChanges();
    [...root().querySelectorAll('button')]
      .find((b) => b.textContent?.trim() === 'Clear filters')!
      .click();
    harness.detectChanges();
    await harness.fixture.whenStable();
    rows({ kind: null, category: null, q: null }).flush(page([txn()]));
    expect(url()).toBe('/transactions');
    expect(pressed()).toEqual(['All']);
  });

  it('Clear filters takes the dates out of the address too', async () => {
    await openWith('/transactions?from=2026-09-01&to=2026-09-30&kind=spend');
    rows({ date_from: '2026-09-01', kind: 'spend' }).flush(page([txn()]));
    harness.detectChanges();
    [...root().querySelectorAll('button')]
      .find((b) => b.textContent?.trim() === 'Clear filters')!
      .click();
    harness.detectChanges();
    await harness.fixture.whenStable();
    http.expectOne((r) => r.params.get('kind') === 'review').flush(page([], { total: 0 }));
    rows({ date_from: null, date_to: null, kind: null }).flush(page([txn()]));
    expect(url()).toBe('/transactions');
  });
});
