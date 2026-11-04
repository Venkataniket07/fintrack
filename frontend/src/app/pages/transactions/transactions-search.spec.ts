import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { account } from '../../testing/account-fixture';
import { category, page, txn } from '../../testing/transaction-fixture';
import { Transactions } from './transactions';

// The top bar's search opens this page with the words in the address; the page asks the API for rows matching
// them and says so.
describe('Transactions page search', () => {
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
  const box = () => root().querySelector<HTMLInputElement>('input[type="search"]')!;
  const list = (q: string | null) =>
    http.expectOne(
      (r) =>
        r.url === '/api/transactions' && r.params.get('limit') === '50' && r.params.get('q') === q,
    );

  async function openWith(url: string) {
    await harness.navigateByUrl(url);
    http.expectOne('/api/accounts').flush([account()]);
    http.expectOne('/api/categories').flush([category()]);
    http.expectOne((r) => r.params.get('kind') === 'review').flush(page([], { total: 0 }));
  }

  it('asks for the rows matching the words in the address, and says so', async () => {
    await openWith('/transactions?q=chai%20chaat');
    list('chai chaat').flush(page([txn()]));
    harness.detectChanges();
    expect(box().value).toBe('chai chaat');
    expect(root().querySelectorAll('.list .row').length).toBe(1);
  });

  it('does not send the words with the review count', async () => {
    await harness.navigateByUrl('/transactions?q=chai');
    http.expectOne('/api/accounts').flush([account()]);
    http.expectOne('/api/categories').flush([category()]);
    const review = http.expectOne((r) => r.params.get('kind') === 'review');
    expect(review.request.params.has('q')).toBe(false);
    review.flush(page([], { total: 0 }));
    list('chai').flush(page([]));
  });

  it('leaves the search box empty when there is no search', async () => {
    await openWith('/transactions');
    list(null).flush(page([txn()]));
    harness.detectChanges();
    expect(box().value).toBe('');
  });

  it('searches again when the address changes while the page is open', async () => {
    await openWith('/transactions?q=chai');
    list('chai').flush(page([txn()]));
    await harness.navigateByUrl('/transactions?q=rent');
    list('rent').flush(page([]));
    harness.detectChanges();
    expect(box().value).toBe('rent');
  });

  it('Clear filters takes the words away, in the list and in the address', async () => {
    await openWith('/transactions?q=chai');
    list('chai').flush(page([txn()]));
    harness.detectChanges();
    [...root().querySelectorAll('button')]
      .find((b) => b.textContent?.trim() === 'Clear filters')!
      .click();
    harness.detectChanges();
    await harness.fixture.whenStable();
    list(null).flush(page([txn()]));
    harness.detectChanges();
    expect(box().value).toBe('');
    expect(TestBed.inject(Router).url).toBe('/transactions');
  });

  describe('the search box', () => {
    beforeEach(async () => {
      vi.useFakeTimers();
      vi.setSystemTime(new Date(2026, 9, 27, 12));
      await openWith('/transactions');
      list(null).flush(page([txn()]));
      harness.detectChanges();
    });

    afterEach(() => vi.useFakeTimers({ toFake: ['Date'] }));

    function type(words: string) {
      const input = box();
      input.focus();
      input.value = words;
      input.dispatchEvent(new Event('input'));
    }

    async function settle() {
      await vi.advanceTimersByTimeAsync(0);
      await harness.fixture.whenStable();
      harness.detectChanges();
    }

    it('asks for the rows once the typing pauses, not on each key', async () => {
      type('c');
      type('ch');
      type('chai');
      await vi.advanceTimersByTimeAsync(200);
      http.expectNone((r) => r.url === '/api/transactions');
      await vi.advanceTimersByTimeAsync(200);
      await settle();
      expect(TestBed.inject(Router).url).toBe('/transactions?q=chai');
      list('chai').flush(page([txn()]));
    });

    it('asks at once on Enter', async () => {
      type('rent');
      box().dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }));
      await settle();
      list('rent').flush(page([]));
      expect(TestBed.inject(Router).url).toBe('/transactions?q=rent');
    });

    it('does not rewrite the box under the typing while the rows load', async () => {
      type('chai');
      await vi.advanceTimersByTimeAsync(400);
      await settle();
      type('chai chaat');
      list('chai').flush(page([txn()]));
      harness.detectChanges();
      expect(box().value).toBe('chai chaat');
    });

    it('takes the words away from the address when the box is emptied', async () => {
      type('chai');
      box().dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }));
      await settle();
      list('chai').flush(page([txn()]));
      type('');
      box().dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }));
      await settle();
      list(null).flush(page([txn()]));
      expect(TestBed.inject(Router).url).toBe('/transactions');
    });
  });
});
