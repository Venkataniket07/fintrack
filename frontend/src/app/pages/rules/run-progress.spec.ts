import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { vi } from 'vitest';
import { Run } from '../../models/rules';
import { buttonIn, flat } from '../../testing/dialog-helpers';
import { run } from '../../testing/rules-fixture';
import { POLL_MS, RunProgress, remaining } from './run-progress';

describe('RunProgress', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<RunProgress>;
  let ended: Run[];

  const apply = (over: Partial<Run> = {}) =>
    run(10, {
      kind: 'apply',
      state: 'running',
      dry_run_id: 9,
      rows_seen: 40,
      rows_changed: 7,
      ...over,
    });

  beforeEach(async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    await TestBed.configureTestingModule({
      imports: [RunProgress],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
    ended = [];
  });

  afterEach(() => {
    fixture.destroy();
    http.verify();
    vi.useRealTimers();
  });

  const root = () => fixture.nativeElement as HTMLElement;

  // The run is read, then the run it is counted against: the preview's rows, or for an undo the rows the apply changed.
  function open(first: Run, basis: Run | null = run(9, { rows_seen: 200 })) {
    fixture = TestBed.createComponent(RunProgress);
    fixture.componentRef.setInput('runId', first.id);
    fixture.componentInstance.finished.subscribe((r) => ended.push(r));
    fixture.detectChanges();
    http.expectOne(`/api/rules/runs/${first.id}`).flush(first);
    const id = first.kind === 'undo' ? first.undoes_run_id : first.dry_run_id;
    if (basis && id !== null) http.expectOne(`/api/rules/runs/${id}`).flush(basis);
    fixture.detectChanges();
  }

  it('says how many transactions it has been through out of the preview, and how many it changed', () => {
    open(apply());
    expect(flat(root())).toContain('Applying the rules…');
    expect(flat(root())).toContain('40 of 200 transactions checked · 7 changed so far');
    const bar = root().querySelector('[role="progressbar"]')!;
    expect(bar.getAttribute('aria-valuenow')).toBe('40');
    expect(bar.getAttribute('aria-valuemax')).toBe('200');
    expect(bar.querySelector('i')!.style.width).toBe('20%');
  });

  it('counts an undo against the rows the apply changed', () => {
    open(
      run(11, { kind: 'undo', state: 'running', undoes_run_id: 10, rows_seen: 3, rows_changed: 3 }),
      run(10, { kind: 'apply', rows_changed: 12 }),
    );
    expect(flat(root())).toContain('Undoing the rules…');
    expect(flat(root())).toContain('3 of 12 transactions checked · 3 put back so far');
  });

  it('shows only a count when there is nothing to count against', () => {
    open(apply({ dry_run_id: null }), null);
    expect(flat(root())).toContain('40 transactions checked · 7 changed so far');
    expect(root().querySelector('i')!.style.width).toBe('0%');
  });

  it('reads the run again every second while it goes on, and says nothing of the end itself', () => {
    open(apply());
    vi.advanceTimersByTime(POLL_MS - 1);
    http.expectNone('/api/rules/runs/10');
    vi.advanceTimersByTime(1);
    http.expectOne('/api/rules/runs/10').flush(apply({ rows_seen: 120, rows_changed: 20 }));
    fixture.detectChanges();
    expect(flat(root())).toContain('120 of 200 transactions checked');
    expect(ended).toEqual([]);
    vi.advanceTimersByTime(POLL_MS);
    const done = apply({ state: 'completed', rows_seen: 200, rows_changed: 31 });
    http.expectOne('/api/rules/runs/10').flush(done);
    expect(ended).toEqual([done]);
    vi.advanceTimersByTime(POLL_MS * 5);
    http.expectNone('/api/rules/runs/10'); // it stops asking once the run is over
  });

  it('tells the page when the run stopped or failed too', () => {
    open(apply());
    vi.advanceTimersByTime(POLL_MS);
    const failed = apply({ state: 'failed', error: 'OperationalError' });
    http.expectOne('/api/rules/runs/10').flush(failed);
    expect(ended).toEqual([failed]);
  });

  it('is there when the page is opened after the run has finished', () => {
    const done = apply({ state: 'completed' });
    open(done);
    expect(ended).toEqual([done]);
  });

  it('stops the run on request and says so', () => {
    open(apply());
    buttonIn(root(), 'Stop')!.click();
    fixture.detectChanges();
    expect(buttonIn(root(), 'Stop')!.disabled).toBe(true);
    const cancelled = apply({ state: 'cancelled' });
    const post = http.expectOne({ method: 'POST', url: '/api/rules/runs/10/cancel' });
    post.flush(cancelled);
    expect(ended).toEqual([cancelled]);
  });

  it('says why a stop was refused and lets it be tried again', () => {
    open(apply());
    buttonIn(root(), 'Stop')!.click();
    http
      .expectOne('/api/rules/runs/10/cancel')
      .flush(
        { detail: { code: 'bad_run_state', message: 'Run 10 is not running.' } },
        { status: 409, statusText: 'Conflict' },
      );
    fixture.detectChanges();
    expect(flat(root().querySelector('.error'))).toBe('Run 10 is not running.');
    expect(buttonIn(root(), 'Stop')!.disabled).toBe(false);
  });

  it('asks again later when the run cannot be read', () => {
    open(apply());
    vi.advanceTimersByTime(POLL_MS);
    http.expectOne('/api/rules/runs/10').error(new ProgressEvent('error'));
    vi.advanceTimersByTime(POLL_MS * 3 - 1);
    http.expectNone('/api/rules/runs/10');
    vi.advanceTimersByTime(1);
    http.expectOne('/api/rules/runs/10').flush(apply());
  });

  it('points to the job', () => {
    open(apply());
    expect(root().querySelector('a')!.getAttribute('href')).toBe('/jobs');
  });

  it('stops asking when the page is left', () => {
    open(apply());
    fixture.destroy();
    vi.advanceTimersByTime(POLL_MS * 5);
    http.expectNone('/api/rules/runs/10');
    fixture = TestBed.createComponent(RunProgress);
  });
});

describe('remaining', () => {
  const start = Date.parse('2026-11-25T06:00:00+00:00');
  const at = (s: number) => start + s * 1000;

  it('goes by the rate so far', () => {
    expect(remaining(40, 200, start, at(10))).toBe('about 40 s left'); // 4 a second, 160 to go
  });

  it('says minutes when it is long', () => {
    expect(remaining(10, 1000, start, at(10))).toBe('about 17 min left'); // 990 s
  });

  it('says nothing before there is a rate, when the total is not known, or at the end', () => {
    expect(remaining(40, 200, start, at(2))).toBeNull();
    expect(remaining(0, 200, start, at(10))).toBeNull();
    expect(remaining(40, null, start, at(10))).toBeNull();
    expect(remaining(200, 200, start, at(10))).toBeNull();
  });
});
