import { HttpErrorResponse, provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { vi } from 'vitest';
import { Job, JobList } from '../../models/jobs';
import { buttonIn, flat } from '../../testing/dialog-helpers';
import { detail, job, list } from '../../testing/jobs-fixture';
import { BUSY_MS, IDLE_MS, Jobs } from './jobs';

describe('Jobs page', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<Jobs>;

  const RUNNING = job(41, {
    job_type: 'rules.run',
    kind: 'Applying rules',
    title: 'Apply version 4',
    state: 'running',
    progress: { done: 1280, total: 3200, unit: 'transactions' },
    cancellable: true,
  });
  const WAITING = job(40, {
    state: 'queued',
    attempts: 1,
    run_after: '2999-01-01T00:00:00.000000+00:00',
    last_error: 'RetryableError',
    cancellable: true,
  });
  const GAVE_UP = job(39, {
    state: 'dead',
    attempts: 3,
    last_error: 'PermanentError',
    retryable: true,
  });
  const DONE = job(38, {
    job_type: 'jobs.prune',
    kind: 'Housekeeping',
    title: 'Remove finished jobs older than 30 days',
  });

  beforeEach(async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    await TestBed.configureTestingModule({
      imports: [Jobs],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    fixture.destroy();
    http.verify();
    vi.useRealTimers();
  });

  const root = () => fixture.nativeElement as HTMLElement;
  const text = () => flat(root());
  const rows = () => [...root().querySelectorAll('tr.job')];

  // The page reads the list, then the first job's history.
  function open(jobs: Job[], over: Partial<JobList> = {}) {
    fixture = TestBed.createComponent(Jobs);
    fixture.detectChanges();
    http.expectOne('/api/jobs').flush(list(jobs, over));
    const first = jobs[0];
    if (first) http.expectOne(`/api/jobs/${first.id}`).flush(detail(first));
    fixture.detectChanges();
  }

  it('lists the jobs with their state, progress and tries, and opens the first one', () => {
    open([RUNNING, WAITING, GAVE_UP, DONE]);
    expect(rows()).toHaveLength(4);
    expect(flat(rows()[0])).toContain('Apply version 4');
    expect(flat(rows()[0])).toContain('Running');
    expect(flat(rows()[0])).toContain('1,280 of 3,200 transactions');
    expect(flat(rows()[2])).toContain('Gave up');
    expect(flat(rows()[2])).toContain('3 of 3');
    expect(flat(root().querySelector('aside')!)).toContain('Apply version 4');
    expect(flat(root().querySelector('aside')!)).toContain('Started, try 1');
  });

  it('counts every state', () => {
    open([RUNNING, WAITING, GAVE_UP, DONE]);
    const kpis = [...root().querySelectorAll('.kpi')].map(
      (k) => `${flat(k.querySelector('.v'))} ${flat(k.querySelector('.n'))}`,
    );
    expect(kpis).toEqual([
      '4 All, last 30 days',
      '1 Running',
      '1 Waiting',
      '1 Gave up',
      '1 Done',
      '0 Stopped',
    ]);
  });

  it('asks for the jobs in a state when its count is chosen, and shows the rest of the counts', () => {
    open([RUNNING, GAVE_UP]);
    (root().querySelectorAll('.kpi')[3] as HTMLButtonElement).click();
    const r = http.expectOne((q) => q.url === '/api/jobs' && q.params.get('state') === 'dead');
    r.flush({ ...list([GAVE_UP]), counts: list([RUNNING, GAVE_UP]).counts });
    http.expectOne('/api/jobs/41').flush(detail(RUNNING));
    fixture.detectChanges();
    expect(rows()).toHaveLength(1);
    expect(text()).toContain('Gave up');
    expect(root().querySelectorAll('.kpi')[3].getAttribute('aria-pressed')).toBe('true');
  });

  it('opens the history of the job that is clicked', () => {
    open([RUNNING, GAVE_UP]);
    (rows()[1] as HTMLElement).click();
    http.expectOne('/api/jobs/39').flush(detail(GAVE_UP, ['Added', 'Started, try 1', 'Gave up']));
    fixture.detectChanges();
    const aside = flat(root().querySelector('aside')!);
    expect(aside).toContain('It gave up after 3 tries.');
    expect(aside).toContain('PermanentError');
    expect(aside).toContain('Gave up');
    expect(buttonIn(root().querySelector('aside')!, 'Try again')).toBeDefined();
    expect(buttonIn(root().querySelector('aside')!, 'Stop')).toBeUndefined();
  });

  it('says a failed job is waiting until its next try', () => {
    open([WAITING]);
    expect(root().querySelector('[data-testid="waits"]')).not.toBeNull();
  });

  it('asks before it stops a job, then stops it', () => {
    open([RUNNING]);
    const aside = root().querySelector('aside')!;
    buttonIn(aside, 'Stop')!.click();
    fixture.detectChanges();
    expect(flat(aside)).toContain('Stop this job?');
    expect(flat(aside)).toContain('can be resumed'); // a rules job
    http.expectNone('/api/jobs/41/cancel');
    buttonIn(aside, 'Stop it')!.click();
    http
      .expectOne('/api/jobs/41/cancel')
      .flush(detail({ ...RUNNING, cancel_requested: true, cancellable: false }));
    http.expectOne('/api/jobs').flush(list([RUNNING]));
    http.expectOne('/api/jobs/41').flush(detail(RUNNING));
    fixture.detectChanges();
    expect(flat(aside)).not.toContain('Stop this job?');
  });

  it('keeps a job going when the question is answered no', () => {
    open([RUNNING]);
    const aside = root().querySelector('aside')!;
    buttonIn(aside, 'Stop')!.click();
    fixture.detectChanges();
    buttonIn(aside, 'Keep it going')!.click();
    fixture.detectChanges();
    http.expectNone('/api/jobs/41/cancel');
    expect(buttonIn(aside, 'Stop')).toBeDefined();
  });

  it('sends a rules job to the Rules page instead of offering to try it again', () => {
    open([{ ...RUNNING, state: 'cancelled', cancellable: false, retryable: false }]);
    const aside = root().querySelector('aside')!;
    expect(buttonIn(aside, 'Try again')).toBeUndefined();
    expect(flat(aside)).toContain('See it on Rules');
  });

  it('tries a job again and says when the API refuses', () => {
    open([GAVE_UP]);
    const aside = root().querySelector('aside')!;
    buttonIn(aside, 'Try again')!.click();
    http
      .expectOne('/api/jobs/39/retry')
      .flush(
        {
          detail: {
            code: 'key_in_use',
            message: 'Another job for the same work is already waiting or running.',
          },
        },
        { status: 409, statusText: 'Conflict' },
      );
    http.expectOne('/api/jobs').flush(list([GAVE_UP]));
    http.expectOne('/api/jobs/39').flush(detail(GAVE_UP));
    fixture.detectChanges();
    expect(flat(aside)).toContain('Another job for the same work is already waiting or running.');
  });

  it('says so when the workers are not running', () => {
    open([WAITING], { running: false });
    expect(root().querySelector('[data-testid="stopped"]')).not.toBeNull();
  });

  it('does not say it while they run', () => {
    open([WAITING]);
    expect(root().querySelector('[data-testid="stopped"]')).toBeNull();
  });

  it('says nothing has run yet, and that nothing matches a filter', () => {
    open([]);
    expect(text()).toContain('Nothing has run yet.');
    (root().querySelectorAll('.kpi')[3] as HTMLButtonElement).click();
    http
      .expectOne((q) => q.url === '/api/jobs' && q.params.get('state') === 'dead')
      .flush({ ...list([]), counts: list([DONE]).counts });
    fixture.detectChanges();
    expect(text()).toContain('No jobs match.');
  });

  it('loads again by itself, often while something runs and rarely when nothing does', () => {
    open([RUNNING]);
    vi.advanceTimersByTime(BUSY_MS - 1);
    http.expectNone('/api/jobs');
    vi.advanceTimersByTime(1);
    http.expectOne('/api/jobs').flush(list([DONE]));
    http.expectOne('/api/jobs/41').flush(detail(RUNNING));
    vi.advanceTimersByTime(BUSY_MS);
    http.expectNone('/api/jobs'); // nothing is running now
    vi.advanceTimersByTime(IDLE_MS - BUSY_MS);
    http.expectOne('/api/jobs').flush(list([DONE]));
    http.expectOne('/api/jobs/41').flush(detail(RUNNING));
  });

  it('stops loading when the page is left', () => {
    open([RUNNING]);
    fixture.destroy();
    vi.advanceTimersByTime(IDLE_MS);
    http.expectNone('/api/jobs');
    fixture = TestBed.createComponent(Jobs);
  });

  it('offers to retry when the list cannot be loaded', () => {
    fixture = TestBed.createComponent(Jobs);
    fixture.detectChanges();
    http
      .expectOne('/api/jobs')
      .error(new ProgressEvent('error'), { status: 0 } satisfies Partial<HttpErrorResponse>);
    fixture.detectChanges();
    expect(root().querySelector('[role="alert"]')).not.toBeNull();
    buttonIn(root(), 'Retry')!.click();
    http.expectOne('/api/jobs').flush(list([]));
  });
});
