import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Component, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { provideRouter } from '@angular/router';
import { TransactionFilter } from '../../models/transaction';
import { account } from '../../testing/account-fixture';
import { buttonIn, flat, tick } from '../../testing/dialog-helpers';
import { category, page, txn } from '../../testing/transaction-fixture';
import { NO_FILTER, TransactionsService } from '../../transactions.service';
import { IN_PANE } from '../tx-detail/tx-detail';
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

    it('does not make a popup opened from the pane narrow', () => {
      start(true);
      show();
      open(rows()[0]);
      const injected = fixture.debugElement.query(By.css('app-tx-detail')).injector.get(IN_PANE);
      expect(injected).toBe(false);
      expect(pane()!.querySelector('app-tx-detail')!.classList.contains('in-pane')).toBe(true);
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
});
