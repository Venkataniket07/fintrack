import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Component, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { provideRouter } from '@angular/router';
import { TransactionFilter } from '../../models/transaction';
import { account } from '../../testing/account-fixture';
import { buttonIn, flat, tick, type } from '../../testing/dialog-helpers';
import { category, page, txn } from '../../testing/transaction-fixture';
import { NO_FILTER, TransactionsService } from '../../transactions.service';
import { Snackbar } from '../snackbar';
import { TxList } from './tx-list';

@Component({
  imports: [TxList],
  template: `<app-tx-list
    inspector="adaptive"
    period="Nov 2026"
    [applied]="applied()"
    [canGoBack]="true"
    [filter]="filter()"
    (clearFilters)="cleared = cleared + 1"
    (goBack)="back = back + 1"
  >
    <p filters id="filters">Filters</p>
  </app-tx-list>`,
})
class Host {
  readonly filter = signal<TransactionFilter>(NO_FILTER);
  readonly applied = signal<string[]>([]);
  cleared = 0;
  back = 0;
}

const FIRST = '/api/transactions?limit=50&offset=0';

// A media query that the test can flip, as the window does when it crosses the pane's width.
function stubWidth(wide: boolean) {
  const listeners = new Set<() => void>();
  const list = {
    matches: wide,
    addEventListener: (_: string, l: () => void) => listeners.add(l),
    removeEventListener: (_: string, l: () => void) => listeners.delete(l),
  };
  vi.stubGlobal('matchMedia', () => list);
  return {
    set(value: boolean) {
      list.matches = value;
      listeners.forEach((l) => l());
    },
  };
}

describe('TxList inspector and empty states', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<Host>;
  let media: ReturnType<typeof stubWidth>;

  function start(wide: boolean) {
    media = stubWidth(wide);
    TestBed.configureTestingModule({
      imports: [Host],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
  }

  afterEach(() => {
    TestBed.inject(Dialog).closeAll();
    vi.unstubAllGlobals();
    http.verify();
  });

  const root = () => fixture.nativeElement as HTMLElement;
  const rows = () => [...root().querySelectorAll<HTMLElement>('.list .row')];
  const pane = () => root().querySelector('.pane');
  const popup = () => document.querySelector('.cdk-overlay-container app-tx-detail');
  const settle = () => {
    fixture.detectChanges();
    tick();
  };

  function show(
    items = [txn({ id: 7 }), txn({ id: 8, txn_date: '2026-11-02' })],
    total = items.length,
  ) {
    http.expectOne('/api/accounts').flush([account()]);
    http.expectOne('/api/categories').flush([category()]);
    http.expectOne(FIRST).flush(page(items, { total }));
    settle();
  }

  // Opening a row loads the people the details offer.
  function open(row: HTMLElement) {
    row.click();
    settle();
    http.match('/api/people').forEach((r) => r.flush({ items: [] }));
    http
      .match((r) => r.url.startsWith('/api/people/row-suggestions'))
      .forEach((r) => r.flush({ items: [] }));
    settle();
  }

  describe('the count', () => {
    it('says nothing until rows are loaded, then how many of how many', () => {
      start(false);
      expect(flat(root().querySelector('.rc'))).toBe('');
      show([txn()], 120);
      expect(flat(root().querySelector('.rc'))).toBe('Showing 1 of 120 transactions');
    });

    it('says only the total once every row is shown, and the noun in the singular for one', () => {
      start(false);
      show([txn()]);
      expect(flat(root().querySelector('.rc'))).toBe('1 transaction');
    });
  });

  describe('the empty lists', () => {
    function empty(filter: Partial<TransactionFilter>, url: string) {
      start(false);
      show([txn()]);
      fixture.componentInstance.filter.set({ ...NO_FILTER, ...filter });
      settle();
      http.expectOne(url).flush(page([]));
      settle();
    }

    it('says nothing is imported, with no filter and no dates, and hides the filters', () => {
      empty({}, FIRST);
      expect(flat(root())).toContain('No transactions yet');
      expect(root().querySelector('#filters')).toBeNull();
      expect(root().querySelector('.list')).toBeNull();
      expect(root().querySelector('.skeleton, .skel')).toBeNull();
    });

    it('names the period, and offers earlier dates, when only the dates are set', () => {
      empty(
        { date_from: '2026-11-01', date_to: '2026-11-30' },
        `${FIRST}&date_from=2026-11-01&date_to=2026-11-30`,
      );
      expect(flat(root())).toContain('No transactions in Nov 2026');
      expect(flat(root())).not.toContain('No transactions yet');
      expect(root().querySelector('#filters')).not.toBeNull();
      buttonIn(root(), 'Earlier dates')!.click();
      expect(fixture.componentInstance.back).toBe(1);
    });

    it('lists the filters in use, and clears them, when the filters leave nothing', () => {
      start(false);
      fixture.componentInstance.applied.set(['Spends', 'Account: Test Savings']);
      show([txn()]);
      fixture.componentInstance.filter.set({
        ...NO_FILTER,
        kind: 'spend',
        date_from: '2026-11-01',
        date_to: '2026-11-30',
      });
      settle();
      http.expectOne(`${FIRST}&date_from=2026-11-01&date_to=2026-11-30&kind=spend`).flush(page([]));
      settle();
      expect(flat(root())).toContain('No transactions match these filters');
      expect(flat(root())).toContain('Nothing in Nov 2026 matches all of these:');
      expect([...root().querySelectorAll('.applied li')].map((li) => flat(li))).toEqual([
        'Spends',
        'Account: Test Savings',
      ]);
      expect(root().querySelector('app-tx-list')!.classList.contains('filtered-empty')).toBe(true);
      buttonIn(root(), 'Clear filters')!.click();
      expect(fixture.componentInstance.cleared).toBe(1);
    });

    it('shows one of loading, empty, error and rows at a time', () => {
      start(false);
      const only = () =>
        [
          ['loading', root().querySelector('[aria-busy="true"]')],
          ['empty', root().querySelector('[data-test="empty"]')],
          ['error', root().querySelector('[data-test="load-error"]')],
          ['rows', root().querySelector('.list:not([aria-busy])')],
        ]
          .filter(([, el]) => el !== null)
          .map(([name]) => name);
      expect(only()).toEqual(['loading']);
      http.expectOne('/api/accounts').flush([account()]);
      http.expectOne('/api/categories').flush([category()]);
      http.expectOne(FIRST).flush('no', { status: 500, statusText: 'Server Error' });
      settle();
      expect(only()).toEqual(['error']);
      buttonIn(root(), 'Retry')!.click();
      settle();
      expect(only()).toEqual(['loading']);
      http.expectOne(FIRST).flush(page([]));
      settle();
      expect(only()).toEqual(['empty']);
    });
  });

  describe('the pane', () => {
    it('opens beside the list on a wide screen, marks the row open and moves the focus into it', () => {
      start(true);
      show();
      open(rows()[0]);
      expect(pane()).not.toBeNull();
      expect(popup()).toBeNull();
      expect(rows()[0].getAttribute('aria-current')).toBe('true');
      expect(rows()[1].hasAttribute('aria-current')).toBe(false);
      expect(document.activeElement).toBe(pane()!.querySelector('h2'));
      // The session warning reads this to leave focus in the details.
      expect(pane()!.hasAttribute('data-focus-owner')).toBe(true);
      expect(root().querySelector('app-tx-list')!.classList.contains('split')).toBe(true);
    });

    it('closes on Escape and puts the focus back on the row', () => {
      start(true);
      show();
      open(rows()[0]);
      pane()!
        .querySelector('h2')!
        .dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
      settle();
      expect(pane()).toBeNull();
      expect(rows()[0].hasAttribute('aria-current')).toBe(false);
      expect(document.activeElement).toBe(rows()[0]);
    });

    it('closes with its Close button', () => {
      start(true);
      show();
      open(rows()[1]);
      pane()!.querySelector<HTMLButtonElement>('button[aria-label="Close"]')!.click();
      settle();
      expect(pane()).toBeNull();
      expect(document.activeElement).toBe(rows()[1]);
    });

    it('does not close on the Escape that closes an open dropdown inside it', () => {
      start(true);
      show();
      open(rows()[0]);
      const list = document.createElement('div');
      list.className = 'sel-list';
      pane()!.append(list);
      list.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
      settle();
      expect(pane()).not.toBeNull();
    });

    it('moves to another row without a popup', () => {
      start(true);
      show();
      open(rows()[0]);
      open(rows()[1]);
      expect(document.querySelectorAll('.pane app-tx-detail').length).toBe(1);
      expect(rows()[1].getAttribute('aria-current')).toBe('true');
      expect(rows()[0].hasAttribute('aria-current')).toBe(false);
    });

    it('closes when the filters change, because the row may no longer be in the list', () => {
      start(true);
      show();
      open(rows()[0]);
      fixture.componentInstance.filter.set({ ...NO_FILTER, kind: 'spend' });
      settle();
      http.expectOne(`${FIRST}&kind=spend`).flush(page([txn({ id: 7 })]));
      settle();
      expect(pane()).toBeNull();
      expect(rows()[0].hasAttribute('aria-current')).toBe(false);
    });
  });

  describe('crossing the pane width', () => {
    it('keeps the open row open: the pane becomes a popup and the popup the pane', () => {
      start(true);
      show();
      open(rows()[1]);
      expect(pane()).not.toBeNull();

      media.set(false);
      settle();
      http.match('/api/people').forEach((r) => r.flush({ items: [] }));
      http
        .match((r) => r.url.startsWith('/api/people/row-suggestions'))
        .forEach((r) => r.flush({ items: [] }));
      settle();
      expect(pane()).toBeNull();
      expect(popup()).not.toBeNull();
      expect(rows()[1].getAttribute('aria-current')).toBe('true');

      media.set(true);
      settle();
      http.match('/api/people').forEach((r) => r.flush({ items: [] }));
      http
        .match((r) => r.url.startsWith('/api/people/row-suggestions'))
        .forEach((r) => r.flush({ items: [] }));
      settle();
      expect(popup()).toBeNull();
      expect(pane()).not.toBeNull();
      expect(rows()[1].getAttribute('aria-current')).toBe('true');
    });

    it('opens the other presentation from the row as last saved, not as it was first opened', () => {
      start(true);
      show();
      open(rows()[0]);
      const svc = (fixture.debugElement.query(By.directive(TxList)).componentInstance as { svc: TransactionsService }).svc;
      svc.replace(txn({ id: 7, note: 'rent split' }));
      media.set(false);
      settle();
      http.match('/api/people').forEach((r) => r.flush({ items: [] }));
      http.match((r) => r.url.startsWith('/api/people/row-suggestions')).forEach((r) => r.flush({ items: [] }));
      settle();
      expect(popup()!.querySelector('textarea')!.value).toBe('rent split');
    });

    it('puts the focus on the pane heading when a popup becomes the pane', () => {
      start(false);
      show();
      open(rows()[0]);
      media.set(true);
      settle();
      http.match('/api/people').forEach((r) => r.flush({ items: [] }));
      http.match((r) => r.url.startsWith('/api/people/row-suggestions')).forEach((r) => r.flush({ items: [] }));
      settle();
      expect(document.activeElement).toBe(pane()!.querySelector('h2'));
    });

    it('opens a popup, not a pane, on a narrow screen, and forgets the row when it is closed', () => {
      start(false);
      show();
      open(rows()[0]);
      expect(popup()).not.toBeNull();
      expect(pane()).toBeNull();
      TestBed.inject(Dialog).closeAll();
      settle();
      expect(rows()[0].hasAttribute('aria-current')).toBe(false);
      media.set(true);
      settle();
      expect(pane()).toBeNull();
    });
  });

  // A payment listed under Past payments replaces the open details, and Back returns to the row before.
  describe('following a related payment', () => {
    const HERE = txn({ id: 7, payee_id: 5, payee_name: 'Test Payee One', description: 'Here Payee' });
    // Dated before the list's range: it is not one of the rows shown.
    const OUTSIDE = txn({ id: 31, payee_id: 5, payee_name: 'Test Payee One', description: 'Outside Payee', txn_date: '2025-12-01' });
    const UNRELATED = txn({ id: 8, txn_date: '2026-11-02' });

    function answerHistory() {
      const history = http.match((r) => r.url === '/api/transactions' && r.params.get('party_id') === '5');
      history.forEach((r) => r.flush({ items: [HERE, OUTSIDE], total: 2, amount_paise: 0, limit: 4, offset: 0 }));
      http.match('/api/people').forEach((r) => r.flush({ items: [] }));
      http.match((r) => r.url.startsWith('/api/people/row-suggestions')).forEach((r) => r.flush({ items: [] }));
      settle();
    }
    const shown = () => (pane() ?? popup())!;
    const title = () => shown().querySelector('#tx-detail-title')?.textContent?.trim();
    const pastButton = () => shown().querySelector<HTMLButtonElement>('[data-past="31"]')!;
    const backButton = () => shown().querySelector<HTMLButtonElement>('button.back');
    const openHere = () => {
      show([HERE, UNRELATED]);
      rows()[0].focus();
      rows()[0].click();
      settle();
      answerHistory();
    };

    for (const wide of [true, false]) {
      describe(wide ? 'in the pane' : 'in the popup', () => {
        it('replaces the details in place, with no second popup, and Back returns to the row', () => {
          start(wide);
          openHere();
          expect(backButton()).toBeNull();
          pastButton().click();
          settle();
          answerHistory();
          expect(title()).toBe('Outside Payee');
          expect(document.querySelectorAll('app-tx-detail')).toHaveLength(1);
          expect(document.querySelectorAll('.cdk-overlay-pane')).toHaveLength(wide ? 0 : 1);
          expect(backButton()).not.toBeNull();
          expect(rows()[0].getAttribute('aria-current')).toBe('true');
          expect(document.activeElement).toBe(shown().querySelector('h2'));

          backButton()!.click();
          settle();
          answerHistory();
          expect(title()).toBe('Here Payee');
          expect(backButton()).toBeNull();
          expect(document.activeElement).toBe(pastButton());
        });

        it('goes back through more than one related payment, one at a time', () => {
          start(wide);
          openHere();
          pastButton().click();
          settle();
          answerHistory();
          // The related row lists the payee's other row: the one the user came from.
          shown().querySelector<HTMLButtonElement>('[data-past="7"]')!.click();
          settle();
          answerHistory();
          expect(title()).toBe('Here Payee');
          backButton()!.click();
          settle();
          answerHistory();
          expect(title()).toBe('Outside Payee');
          backButton()!.click();
          settle();
          answerHistory();
          expect(title()).toBe('Here Payee');
          expect(backButton()).toBeNull();
        });

        it('leaves the list, its filter and its page alone', () => {
          start(wide);
          openHere();
          const before = rows().length;
          pastButton().click();
          settle();
          answerHistory();
          expect(rows()).toHaveLength(before);
          // http.verify() in afterEach fails on any list request made by following.
        });

        it('closes everything on Close and gives the keyboard back to the row it began at', async () => {
          start(wide);
          openHere();
          pastButton().click();
          settle();
          answerHistory();
          shown().querySelector<HTMLButtonElement>('button[aria-label="Close"]')!.click();
          settle();
          await fixture.whenStable();
          expect(pane()).toBeNull();
          expect(popup()).toBeNull();
          expect(document.activeElement).toBe(rows()[0]);
          rows()[0].click();
          settle();
          answerHistory();
          expect(title()).toBe('Here Payee');
          expect(backButton()).toBeNull();
        });

        // Following within the note's pause, with the answers slow or refused, and several hops in a row.
        describe('a note still waiting to be saved', () => {
          const note = () => shown().querySelector<HTMLTextAreaElement>('#d-note-text')!;
          beforeEach(() => vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] }));
          afterEach(() => vi.useRealTimers());

          it('is saved on the row it was typed on, even when the answer comes after the hop', () => {
            start(wide);
            openHere();
            type(note(), 'Test note text');
            pastButton().click();
            settle();
            const sent = http.expectOne('/api/transactions/7');
            expect(sent.request.body).toEqual({ note: 'Test note text' });
            answerHistory();
            expect(title()).toBe('Outside Payee');
            sent.flush({ ...HERE, note: 'Test note text' });
            settle();
            expect(note().value).toBe('');
            http.expectNone('/api/transactions/31');
            backButton()!.click();
            settle();
            answerHistory();
            expect(note().value).toBe('Test note text');
          });

          it('keeps each row’s own text over several hops', () => {
            start(wide);
            openHere();
            type(note(), 'Test one');
            pastButton().click();
            settle();
            http.expectOne('/api/transactions/7').flush({ ...HERE, note: 'Test one' });
            answerHistory();
            type(note(), 'Test two');
            shown().querySelector<HTMLButtonElement>('[data-past="7"]')!.click();
            settle();
            const second = http.expectOne('/api/transactions/31');
            expect(second.request.body).toEqual({ note: 'Test two' });
            second.flush({ ...OUTSIDE, note: 'Test two' });
            answerHistory();
            expect(title()).toBe('Here Payee');
            expect(note().value).toBe('Test one');
          });

          it('says it was not saved when the server or the network refuses it after the hop', () => {
            start(wide);
            openHere();
            type(note(), 'Test note text');
            pastButton().click();
            settle();
            http.expectOne('/api/transactions/7').error(new ProgressEvent('error'));
            answerHistory();
            expect(TestBed.inject(Snackbar).current()?.text).toBe(
              'Your last note was not saved. Could not reach the local API. Check that it is running, then try again.',
            );
            expect(title()).toBe('Outside Payee');
          });
        });

        it('saves a note on the related payment, not on the row it was followed from', () => {
          vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
          try {
            start(wide);
            openHere();
            pastButton().click();
            settle();
            answerHistory();
            type(shown().querySelector<HTMLTextAreaElement>('#d-note-text')!, 'Test note text');
            vi.advanceTimersByTime(800);
            http.expectNone('/api/transactions/7');
            http.expectOne('/api/transactions/31').flush({ ...OUTSIDE, note: 'Test note text' });
            settle();
            backButton()!.click();
            settle();
            answerHistory();
            expect(shown().querySelector<HTMLTextAreaElement>('#d-note-text')!.value).toBe('');
          } finally {
            vi.useRealTimers();
          }
        });
      });
    }

    it('closes the pane on Escape from a related payment', async () => {
      start(true);
      openHere();
      pastButton().click();
      settle();
      answerHistory();
      pane()!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
      settle();
      await fixture.whenStable();
      expect(pane()).toBeNull();
      expect(document.activeElement).toBe(rows()[0]);
    });

    // A save refused for want of a session waits for Retry; leaving the details would lose it.
    for (const wide of [true, false]) {
      it(`does not go Back, or reopen the same row, while a refused save waits for Retry (${wide ? 'pane' : 'popup'})`, () => {
        vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
        try {
          start(wide);
          openHere();
          pastButton().click();
          settle();
          answerHistory();
          type(shown().querySelector<HTMLTextAreaElement>('#d-note-text')!, 'Test note text');
          vi.advanceTimersByTime(800);
          http
            .expectOne('/api/transactions/31')
            .flush({ detail: 'Log in first.' }, { status: 401, statusText: 'Unauthorized' });
          settle();
          backButton()!.click();
          settle();
          expect(title()).toBe('Outside Payee');
          expect(shown().querySelector('.stamp')?.textContent).toContain('not saved yet');
          expect(buttonIn(shown(), 'Retry')).toBeDefined();
        } finally {
          vi.useRealTimers();
        }
      });
    }

    it('does not rebuild the row already shown in the pane when its list row is clicked again', () => {
      vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
      try {
        start(true);
        openHere();
        type(shown().querySelector<HTMLTextAreaElement>('#d-note-text')!, 'Test note text');
        vi.advanceTimersByTime(800);
        http
          .expectOne('/api/transactions/7')
          .flush({ detail: 'Log in first.' }, { status: 401, statusText: 'Unauthorized' });
        settle();
        rows()[0].click();
        settle();
        expect(buttonIn(shown(), 'Retry')).toBeDefined();
        expect(shown().querySelector<HTMLTextAreaElement>('#d-note-text')!.value).toBe('Test note text');
      } finally {
        vi.useRealTimers();
      }
    });

    it('closes the list of all payments when the window crosses the pane width and replaces the details', () => {
      start(true);
      show([HERE, UNRELATED]);
      rows()[0].click();
      settle();
      const more = [41, 42, 43].map((id) => txn({ id, payee_id: 5, payee_name: 'Test Payee One', description: `Past ${id}` }));
      http
        .match((r) => r.url === '/api/transactions' && r.params.get('party_id') === '5')
        .forEach((r) => r.flush({ items: [HERE, OUTSIDE, ...more], total: 5, amount_paise: 0, limit: 4, offset: 0 }));
      http.match('/api/people').forEach((r) => r.flush({ items: [] }));
      http.match((r) => r.url.startsWith('/api/people/row-suggestions')).forEach((r) => r.flush({ items: [] }));
      settle();
      buttonIn(shown(), 'Show all 4')!.click();
      settle();
      http
        .match((r) => r.url === '/api/transactions' && r.params.get('party_id') === '5')
        .forEach((r) => r.flush({ items: [HERE, OUTSIDE], total: 2, amount_paise: 0, limit: 50, offset: 0 }));
      expect(document.querySelector('.ft-history')).not.toBeNull();
      media.set(false);
      settle();
      answerHistory();
      expect(document.querySelector('.ft-history')).toBeNull();
      expect(popup()).not.toBeNull();
    });

    it('keeps the related payment open, with Back, when the window crosses the pane width', () => {
      start(true);
      openHere();
      pastButton().click();
      settle();
      answerHistory();
      media.set(false);
      settle();
      answerHistory();
      expect(popup()).not.toBeNull();
      expect(title()).toBe('Outside Payee');
      backButton()!.click();
      settle();
      answerHistory();
      expect(title()).toBe('Here Payee');
    });
  });
});
