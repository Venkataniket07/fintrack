import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { JobsService } from './jobs.service';
import { detail, job, list, schedule } from './testing/jobs-fixture';

describe('JobsService', () => {
  let http: HttpTestingController;
  let svc: JobsService;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    svc = TestBed.inject(JobsService);
  });

  afterEach(() => http.verify());

  it('asks for every job with no filter, and for a state and a kind when they are chosen', () => {
    svc.list(null, null).subscribe();
    expect(http.expectOne('/api/jobs').request.params.keys()).toEqual([]);
    svc.list('dead', 'rules.run').subscribe();
    const r = http.expectOne((q) => q.url === '/api/jobs' && q.params.get('state') === 'dead');
    expect(r.request.params.get('kind')).toBe('rules.run');
    r.flush(list([]));
  });

  it('reads one job and acts on it', () => {
    const j = job(7, { state: 'dead', retryable: true });
    svc.detail(7).subscribe((d) => expect(d.job.id).toBe(7));
    http.expectOne('/api/jobs/7').flush(detail(j));
    svc.cancel(7).subscribe();
    const c = http.expectOne('/api/jobs/7/cancel');
    expect(c.request.method).toBe('POST');
    c.flush(detail(j));
    svc.retry(7).subscribe();
    const t = http.expectOne('/api/jobs/7/retry');
    expect(t.request.method).toBe('POST');
    t.flush(detail(j));
  });

  it('lists the schedules and switches one', () => {
    let got: number[] = [];
    svc.schedules().subscribe((s) => (got = s.map((x) => x.id)));
    http.expectOne('/api/jobs/schedules').flush({ schedules: [schedule(1)] });
    expect(got).toEqual([1]);
    svc.setSchedule(1, false).subscribe();
    const r = http.expectOne('/api/jobs/schedules/1');
    expect(r.request.method).toBe('PUT');
    expect(r.request.body).toEqual({ enabled: false });
    r.flush(schedule(1, { enabled: false }));
  });
});
