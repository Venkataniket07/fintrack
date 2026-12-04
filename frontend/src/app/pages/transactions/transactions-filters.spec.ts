import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { account } from '../../testing/account-fixture';
import { category, page, txn } from '../../testing/transaction-fixture';
import { Transactions } from './transactions';

const FIRST = '/api/transactions?limit=50&offset=0';
const REVIEW = '/api/transactions?limit=1&offset=0&kind=review';

// The review count, the search words, the phone's summary chips and the empty states' wiring on the page.
describe('Transactions page filters', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<Transactions>;

  function start(phone: boolean) {
    vi.stubGlobal('matchMedia', () => ({
      matches: phone,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
    TestBed.configureTestingModule({
      imports: [Transactions],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(Transactions);
    fixture.detectChanges();
  }

  afterEach(() => {
    TestBed.inject(Dialog).closeAll();
    vi.unstubAllGlobals();
    http.verify();
  });

  const root = () => fixture.nativeElement as HTMLElement;
  const counts = () =>
    [...root().querySelectorAll('.chips .cnt')].map((c) => c.textContent?.trim());
  const search = () => root().querySelector<HTMLInputElement>('input[type="search"]')!;

  function answerLists(items = [txn()], review: number | 'fail' = 3) {
    http.expectOne('/api/accounts').flush([account()]);
    http.expectOne('/api/categories').flush([category()]);
    http.expectOne(FIRST).flush(page(items, { total: items.length }));
    const count = http.expectOne(REVIEW);
    if (review === 'fail') count.flush('no', { status: 500, statusText: 'Server Error' });
    else count.flush(page([], { total: review }));
    fixture.detectChanges();
  }

  describe('the review count', () => {
    it('is not shown until the count is answered', () => {
      start(false);
      expect(counts()).toEqual([]);
      answerLists([txn()], 3);
      expect(counts()).toEqual(['3']);
    });

    it('is not shown, and is not 0, when the count fails', () => {
      start(false);
      answerLists([txn()], 'fail');
      expect(counts()).toEqual([]);
      expect(root().textContent).toContain('Review');
    });

    it('goes away while a new account is counted, and comes back with its own number', () => {
      start(false);
      answerLists([txn()], 3);
      const select = root().querySelector<HTMLSelectElement>('select[aria-label="Account"]')!;
      select.value = String(account().id);
      select.dispatchEvent(new Event('change'));
      fixture.detectChanges();
      const asked = http.match((r) => r.urlWithParams.includes('kind=review'));
      expect(asked.length).toBe(1);
      expect(counts()).toEqual([]);
      asked[0].flush(page([], { total: 1 }));
      http
        .match((r) => !r.urlWithParams.includes('kind=review'))
        .forEach((r) => r.flush(page([txn()])));
      fixture.detectChanges();
      expect(counts()).toEqual(['1']);
    });
  });

  describe('the search box', () => {
    it('says it reads all dates when no dates are chosen', () => {
      start(false);
      answerLists();
      expect(search().getAttribute('aria-label')).toBe('Search all transactions');
      expect(search().placeholder).toBe('Search all dates by payee or note…');
    });

    it('has a shorter placeholder on a phone', () => {
      start(true);
      answerLists();
      expect(search().placeholder).toBe('Search all dates…');
    });
  });

  describe('a phone', () => {
    it('folds the filters behind a button that says how many are in use', () => {
      start(true);
      answerLists();
      const button = root().querySelector<HTMLButtonElement>('.fbtn')!;
      expect(button.getAttribute('aria-expanded')).toBe('false');
      expect(button.querySelector('.fcount')).toBeNull();
      expect(root().querySelector('.fpanel')!.classList.contains('open')).toBe(false);
      button.click();
      fixture.detectChanges();
      expect(button.getAttribute('aria-expanded')).toBe('true');
      expect(root().querySelector('.fpanel')!.classList.contains('open')).toBe(true);
      expect(root().querySelector('.sum')).toBeNull();
    });

    it('shows the queue and the filters in use as chips that take them off', () => {
      start(true);
      answerLists([txn()], 4);
      const sum = () => [...root().querySelectorAll<HTMLButtonElement>('.sum .chip')];
      expect(sum().map((c) => c.textContent?.replace(/\s+/g, ' ').trim())).toEqual(['Review 4']);
      sum()[0].click();
      fixture.detectChanges();
      http.expectOne(`${FIRST}&kind=review`).flush(page([txn()]));
      fixture.detectChanges();
      expect(sum()[0].getAttribute('aria-pressed')).toBe('true');
      expect(root().querySelector('.fcount')!.textContent?.trim()).toBe('1');
    });
  });

  describe('when nothing is imported', () => {
    it('hides the filters, which would have nothing to filter', () => {
      start(false);
      answerLists([], 0);
      expect(root().querySelector('.filters')).toBeNull();
      expect(root().textContent).toContain('No transactions yet');
    });
  });
});
