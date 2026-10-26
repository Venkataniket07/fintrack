import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { ReportService } from './report.service';
import { summary } from './testing/report-fixture';

describe('ReportService', () => {
  let http: HttpTestingController;
  let service: ReportService;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    http = TestBed.inject(HttpTestingController);
    service = TestBed.inject(ReportService);
  });

  afterEach(() => http.verify());

  const call = () => http.expectOne((r) => r.url === '/api/reports/summary');

  it('asks for the period by both dates and keeps the answer', () => {
    service.load('2026-10-01', '2026-10-26');
    expect(service.state()).toBe('loading');
    const req = call();
    expect(req.request.method).toBe('GET');
    expect(req.request.params.get('date_from')).toBe('2026-10-01');
    expect(req.request.params.get('date_to')).toBe('2026-10-26');
    req.flush(summary());
    expect(service.state()).toBe('ready');
    expect(service.summary()?.income.total_paise).toBe(9100000);
  });

  it('keeps the totals on screen during a quiet reload, replaces them with the new answer, and keeps them if it fails', () => {
    service.load('2026-10-01', '2026-10-26');
    call().flush(summary());
    service.load('2026-10-01', '2026-10-26', true);
    expect(service.state()).toBe('ready');
    expect(service.summary()).not.toBeNull();
    call().flush(summary({ has_imports: false }));
    expect(service.summary()?.has_imports).toBe(false);
    service.load('2026-10-01', '2026-10-26', true);
    call().flush('down', { status: 500, statusText: 'Server Error' });
    expect(service.state()).toBe('ready');
    expect(service.summary()?.has_imports).toBe(false);
  });

  it('a newer period cancels an older one still in flight', () => {
    service.load('2026-09-01', '2026-09-30');
    const slow = call();
    service.load('2026-10-01', '2026-10-26');
    expect(slow.cancelled).toBe(true);
    call().flush(summary({ date_from: '2026-10-01' }));
    expect(service.summary()?.date_from).toBe('2026-10-01');
  });

  it("keeps the API's own words when it refuses the period, and drops the old totals", () => {
    service.load('2026-10-01', '2026-10-26');
    call().flush(summary());
    service.load('2024-01-01', '2026-10-26');
    call().flush(
      { detail: { code: 'range_too_long', message: 'Choose up to one year.' } },
      { status: 400, statusText: 'Bad Request' },
    );
    expect(service.state()).toBe('ready');
    expect(service.refusal()).toBe('Choose up to one year.');
    expect(service.summary()).toBeNull();
  });

  it('reports a failure to reach the API, and recovers on the next load', () => {
    service.load('2026-10-01', '2026-10-26');
    call().flush('down', { status: 500, statusText: 'Server Error' });
    expect(service.state()).toBe('error');
    expect(service.refusal()).toBe('');
    service.load('2026-10-01', '2026-10-26');
    call().flush(summary());
    expect(service.state()).toBe('ready');
  });

  it('clears an earlier refusal when a new load starts', () => {
    service.load('2024-01-01', '2026-10-26');
    call().flush({ detail: { code: 'bad_range', message: 'x' } }, { status: 400, statusText: 'Bad Request' });
    service.load('2026-10-01', '2026-10-26');
    expect(service.refusal()).toBe('');
    call().flush(summary());
  });
});
