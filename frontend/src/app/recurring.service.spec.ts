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
