import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { RecurringService } from './recurring.service';
import { series } from './testing/series-fixture';
import { WaitingService } from './waiting.service';

describe('RecurringService', () => {
  let svc: RecurringService;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    svc = TestBed.inject(RecurringService);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('loads every series in one call', () => {
    svc.load();
    expect(svc.state()).toBe('loading');
    http.expectOne('/api/recurring').flush({ items: [series({ id: 1 }), series({ id: 2, status: 'confirmed' })] });
    expect(svc.state()).toBe('ready');
    expect(svc.items().map((s) => s.id)).toEqual([1, 2]);
  });

  it('goes to error when the load fails, and keeps the list on a quiet failure', () => {
    svc.load();
    http.expectOne('/api/recurring').flush('down', { status: 500, statusText: 'Server Error' });
    expect(svc.state()).toBe('error');

    svc.items.set([series()]);
    svc.state.set('ready');
    svc.load(true);
    expect(svc.state()).toBe('ready');
    http.expectOne('/api/recurring').flush('down', { status: 500, statusText: 'Server Error' });
    expect(svc.state()).toBe('ready');
    expect(svc.items().length).toBe(1);
  });

  it('cancels a load that a newer one overtakes', () => {
    svc.load();
    const first = http.expectOne('/api/recurring');
    svc.load();
    expect(first.cancelled).toBe(true);
    http.expectOne('/api/recurring').flush({ items: [series({ id: 7 })] });
    expect(svc.items().map((s) => s.id)).toEqual([7]);
  });

  it('keeps how many there are in all, and fetches the next page from where the list ends', () => {
    svc.load();
    http.expectOne('/api/recurring').flush({ items: [series({ id: 1 }), series({ id: 2 })], total: 5 });
    expect(svc.total()).toBe(5);

    svc.more();
    expect(svc.loadingMore()).toBe(true);
    http.expectOne('/api/recurring?offset=2').flush({ items: [series({ id: 3 }), series({ id: 4 })], total: 5 });
    expect(svc.items().map((s) => s.id)).toEqual([1, 2, 3, 4]);
    expect(svc.loadingMore()).toBe(false);
  });

  it('asks for nothing more when every series is on screen, or while a page is coming', () => {
    svc.items.set([series({ id: 1 })]);
    svc.total.set(1);
    svc.more();
    http.expectNone('/api/recurring?offset=1');

    svc.total.set(3);
    svc.more();
    svc.more();
    http.expectOne('/api/recurring?offset=1').flush({ items: [series({ id: 2 })], total: 3 });
  });

  it('steps back by the decisions made, so a series that moved up is not skipped, and drops what it has', () => {
    svc.load();
    http
      .expectOne('/api/recurring')
      .flush({ items: [series({ id: 1 }), series({ id: 2 }), series({ id: 3 })], total: 6 });
    svc.confirm(1).subscribe();
    http.expectOne('/api/recurring/1/confirm').flush(series({ id: 1, status: 'confirmed' }));

    svc.more();
    // Id 1 left the suggestions for the confirmed group, so the page now begins a place earlier.
    http
      .expectOne('/api/recurring?offset=2')
      .flush({ items: [series({ id: 3 }), series({ id: 4 }), series({ id: 5 })], total: 6 });
    expect(svc.items().map((s) => s.id)).toEqual([1, 2, 3, 4, 5]);
    expect(svc.items()[0].status).toBe('confirmed');
  });

  it('says so when a page cannot be fetched, keeps the list, and tries again on request', () => {
    svc.items.set([series({ id: 1 })]);
    svc.total.set(2);
    svc.more();
    http.expectOne('/api/recurring?offset=1').flush('down', { status: 500, statusText: 'Server Error' });
    expect(svc.moreFailed()).toBe(true);
    expect(svc.loadingMore()).toBe(false);
    expect(svc.items().length).toBe(1);

    svc.more();
    expect(svc.moreFailed()).toBe(false);
    http.expectOne('/api/recurring?offset=1').flush({ items: [series({ id: 2 })], total: 2 });
    expect(svc.items().length).toBe(2);
  });

  it('a fresh load drops a page still on its way', () => {
    svc.items.set([series({ id: 1 })]);
    svc.total.set(2);
    svc.more();
    const page = http.expectOne('/api/recurring?offset=1');
    svc.load(true);
    expect(page.cancelled).toBe(true);
    expect(svc.loadingMore()).toBe(false);
    http.expectOne('/api/recurring').flush({ items: [series({ id: 9 })], total: 1 });
  });

  it('asks the sidebar to count again after a decision', () => {
    TestBed.inject(WaitingService).start();
    svc.dismiss(2).subscribe();
    http.expectOne('/api/recurring/2/dismiss').flush(series({ id: 2, status: 'dismissed' }));
    http.expectOne('/api/waiting').flush({ recurring: 0, transfers: 0, people: 0 });
  });

  it('confirms with a bodyless POST and swaps in the series the server answers with', () => {
    svc.items.set([series({ id: 1 }), series({ id: 2 })]);
    svc.confirm(2).subscribe();
    const req = http.expectOne('/api/recurring/2/confirm');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toBeNull();
    req.flush(series({ id: 2, status: 'confirmed' }));
    expect(svc.items().map((s) => s.status)).toEqual(['suggested', 'confirmed']);
  });

  it('dismisses the same way', () => {
    svc.items.set([series({ id: 1 })]);
    svc.dismiss(1).subscribe();
    http.expectOne('/api/recurring/1/dismiss').flush(series({ id: 1, status: 'dismissed', next_due: null }));
    expect(svc.items()[0].status).toBe('dismissed');
  });

  it('leaves the list alone when a decision is refused', () => {
    svc.items.set([series({ id: 1 })]);
    let failed = false;
    svc.confirm(1).subscribe({ error: () => (failed = true) });
    http
      .expectOne('/api/recurring/1/confirm')
      .flush({ detail: { code: 'unknown_series', message: 'gone' } }, { status: 404, statusText: 'Not Found' });
    expect(failed).toBe(true);
    expect(svc.items()[0].status).toBe('suggested');
  });
});
