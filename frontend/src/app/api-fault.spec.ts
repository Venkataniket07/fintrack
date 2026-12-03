import { HttpClient, HttpErrorResponse, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { ApiFault, faultInterceptor } from './api-fault';
import { LoadFailure } from './shared/load-failure';

const DEFAULT = 'Check that the local API is running, then try again.';
const BUSY = 'FinTrack is busy with another change. Try again in a moment.';

describe('ApiFault', () => {
  let fault: ApiFault;
  const failed = (status: number, body: unknown = null) => new HttpErrorResponse({ status, error: body, statusText: 'x' });

  beforeEach(() => {
    vi.useFakeTimers();
    fault = TestBed.inject(ApiFault);
  });
  afterEach(() => vi.useRealTimers());

  it('says to check the API when nothing is known, as before', () => {
    expect(fault.hint()).toBe(DEFAULT);
    expect(fault.hint(false)).toBe('Check that the local API is running.');
  });

  it('says to check the API when nothing answered', () => {
    fault.note(failed(0));
    expect(fault.hint()).toBe(DEFAULT);
  });

  it('gives the API\'s own sentence for a busy database', () => {
    fault.note(failed(503, { detail: { code: 'database_busy', message: BUSY } }));
    expect(fault.hint()).toBe(`${BUSY} Try again.`);
    expect(fault.hint(false)).toBe(BUSY);
  });

  it('gives the sentence with its reference for a fault', () => {
    fault.note(failed(500, { detail: { code: 'internal_error', message: 'Something went wrong. Reference ab12.' } }));
    expect(fault.hint()).toContain('Reference ab12.');
  });

  it('keeps the default for a 500 that carries no sentence', () => {
    fault.note(failed(500, 'boom'));
    expect(fault.hint()).toBe(DEFAULT);
  });

  it('does not show a bare string detail, which is not written for the person', () => {
    fault.note(failed(500, { detail: 'down' }));
    expect(fault.hint()).toBe(DEFAULT);
  });

  it('forgets a fault after fifteen seconds, so an old one is not blamed for a new failure', () => {
    fault.note(failed(503, { detail: { code: 'database_busy', message: BUSY } }));
    vi.advanceTimersByTime(16_000);
    expect(fault.hint()).toBe(DEFAULT);
  });

  it('forgets a fault when a later request succeeds', () => {
    fault.note(failed(503, { detail: { code: 'database_busy', message: BUSY } }));
    fault.succeeded();
    expect(fault.hint()).toBe(DEFAULT);
  });
});

describe('faultInterceptor', () => {
  it('notes a failed request and clears on a good one', () => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(withInterceptors([faultInterceptor])), provideHttpClientTesting()],
    });
    const http = TestBed.inject(HttpTestingController);
    const client = TestBed.inject(HttpClient);
    const fault = TestBed.inject(ApiFault);
    client.get('/api/a').subscribe({ error: () => undefined });
    http.expectOne('/api/a').flush({ detail: { code: 'database_busy', message: BUSY } }, { status: 503, statusText: 'Busy' });
    expect(fault.hint()).toBe(`${BUSY} Try again.`);
    client.get('/api/b').subscribe();
    http.expectOne('/api/b').flush({});
    expect(fault.hint()).toBe(DEFAULT);
    http.verify();
  });
});

@Component({ imports: [LoadFailure], template: `<p><app-load-failure lead="Could not load the totals." /></p>` })
class WithRetry {}
@Component({ imports: [LoadFailure], template: `<p><app-load-failure lead="Could not read this setting." [retry]="false" /></p>` })
class WithoutRetry {}

describe('LoadFailure', () => {
  const text = (c: new () => object) => {
    const f = TestBed.createComponent(c);
    f.detectChanges();
    return (f.nativeElement as HTMLElement).textContent?.replace(/\s+/g, ' ').trim();
  };

  it('keeps the old sentence when nothing is known', () => {
    expect(text(WithRetry)).toBe(`Could not load the totals. ${DEFAULT}`);
    expect(text(WithoutRetry)).toBe('Could not read this setting. Check that the local API is running.');
  });

  it('says why when the API gave its own sentence', () => {
    TestBed.inject(ApiFault).note(
      new HttpErrorResponse({ status: 503, statusText: 'x', error: { detail: { code: 'database_busy', message: BUSY } } }),
    );
    expect(text(WithRetry)).toBe(`Could not load the totals. ${BUSY} Try again.`);
  });
});
