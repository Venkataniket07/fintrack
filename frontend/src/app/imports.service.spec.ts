import { HttpErrorResponse, provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { TimeoutError } from 'rxjs';
import { ImportsService, importFailure } from './imports.service';
import { commitResult, preview } from './testing/import-fixture';

describe('ImportsService', () => {
  let http: HttpTestingController;
  let service: ImportsService;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    service = TestBed.inject(ImportsService);
  });

  afterEach(() => http.verify());

  it('uploads one file as multipart under the name "file"', () => {
    const file = new File(['x'], 'test.xlsx');
    let got = '';
    service.preview(file).subscribe((p) => (got = p.token));
    const req = http.expectOne('/api/imports/preview');
    expect(req.request.method).toBe('POST');
    const body = req.request.body as FormData;
    expect((body.get('file') as File).name).toBe('test.xlsx');
    expect(body.has('password')).toBe(false);
    expect(body.has('bank')).toBe(false);
    req.flush(preview({ token: 'abc' }));
    expect(got).toBe('abc');
  });

  describe('afterSteps (the steps after an import)', () => {
    beforeEach(() => vi.useFakeTimers());
    afterEach(() => vi.useRealTimers());

    const ask = (id = 7) => http.expectOne(`/api/imports/${id}/steps`);

    it('asks until they stop running, then says how they ended', () => {
      let ended: string | undefined;
      service.afterSteps(7).subscribe((s) => (ended = s));
      http.expectNone('/api/imports/7/steps');
      vi.advanceTimersByTime(1000);
      ask().flush({ status: 'running' });
      expect(ended).toBeUndefined();
      vi.advanceTimersByTime(1500);
      ask().flush({ status: 'done' });
      expect(ended).toBe('done');
      vi.advanceTimersByTime(10_000);
      http.expectNone('/api/imports/7/steps');
    });

    it('passes on that a step failed', () => {
      let ended: string | undefined;
      service.afterSteps(7).subscribe((s) => (ended = s));
      vi.advanceTimersByTime(1000);
      ask().flush({ status: 'failed' });
      expect(ended).toBe('failed');
    });

    it('ends as done when the server cannot be asked, so the page still reads again', () => {
      let ended: string | undefined;
      service.afterSteps(7).subscribe((s) => (ended = s));
      vi.advanceTimersByTime(1000);
      ask().flush('gone', { status: 404, statusText: 'Not Found' });
      expect(ended).toBe('done');
    });

    it('does not ask again while an answer is still awaited', () => {
      service.afterSteps(7).subscribe();
      vi.advanceTimersByTime(1000);
      const first = ask();
      vi.advanceTimersByTime(4500);
      http.expectNone('/api/imports/7/steps');
      first.flush({ status: 'running' });
      vi.advanceTimersByTime(1500);
      ask().flush({ status: 'done' });
    });

    it('stops asking after about ten minutes and ends as done', () => {
      let ended: string | undefined;
      service.afterSteps(7).subscribe((s) => (ended = s));
      vi.advanceTimersByTime(1000);
      for (let i = 0; i < 400; i++) {
        ask().flush({ status: 'running' });
        vi.advanceTimersByTime(1500);
      }
      expect(ended).toBe('done');
      http.expectNone('/api/imports/7/steps');
    });
  });

  it('sends the password and the bank only when given', () => {
    service.preview(new File(['x'], 'test.pdf'), 'secret', 'SBI').subscribe();
    const req = http.expectOne('/api/imports/preview');
    const body = req.request.body as FormData;
    expect(body.get('password')).toBe('secret');
    expect(body.get('bank')).toBe('SBI');
    req.flush(preview());
  });

  it('asks again for a held preview with another bank, by token', () => {
    service.refresh('t o/k', 'Indian Bank').subscribe();
    const req = http.expectOne((r) => r.url === '/api/imports/preview/t%20o%2Fk');
    expect(req.request.method).toBe('GET');
    expect(req.request.params.get('bank')).toBe('Indian Bank');
    req.flush(preview());
  });

  it('commits with the body as given', () => {
    let result: number | undefined;
    service
      .commit({ token: 'abc', account_id: 4, accept_breaks: false })
      .subscribe((r) => (result = r.rows_new));
    const req = http.expectOne('/api/imports/commit');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ token: 'abc', account_id: 4, accept_breaks: false });
    req.flush(commitResult({ rows_new: 7 }));
    expect(result).toBe(7);
  });

  it('runs one preview request at a time, in the order asked', () => {
    const first = new File(['1'], 'one.xlsx');
    const second = new File(['2'], 'two.xlsx');
    const done: string[] = [];
    service.preview(first).subscribe((p) => done.push(p.token));
    service.preview(second).subscribe((p) => done.push(p.token));
    const open = http.match('/api/imports/preview');
    expect(open.length).toBe(1);
    expect(((open[0].request.body as FormData).get('file') as File).name).toBe('one.xlsx');
    open[0].flush(preview({ token: 'one' }));
    const next = http.expectOne('/api/imports/preview');
    expect(((next.request.body as FormData).get('file') as File).name).toBe('two.xlsx');
    next.flush(preview({ token: 'two' }));
    expect(done).toEqual(['one', 'two']);
  });

  it('lets the next preview run after one fails', () => {
    let failed = '';
    service
      .preview(new File(['1'], 'one.pdf'))
      .subscribe({ error: (e: HttpErrorResponse) => (failed = importFailure(e).code) });
    service.preview(new File(['2'], 'two.pdf')).subscribe();
    http
      .match('/api/imports/preview')[0]
      .flush(
        { detail: { code: 'password_required', message: 'needs a password' } },
        { status: 422, statusText: 'Unprocessable' },
      );
    expect(failed).toBe('password_required');
    http.expectOne('/api/imports/preview').flush(preview());
  });

  it('cancels a preview that is abandoned while it runs, and starts the next one', () => {
    const first = service.preview(new File(['1'], 'one.pdf')).subscribe();
    service.preview(new File(['2'], 'two.pdf')).subscribe();
    const running = http.expectOne('/api/imports/preview');
    first.unsubscribe();
    expect(running.cancelled).toBe(true);
    const next = http.expectOne('/api/imports/preview');
    expect(((next.request.body as FormData).get('file') as File).name).toBe('two.pdf');
    next.flush(preview());
  });

  it('never sends a preview that is abandoned before its turn', () => {
    service.preview(new File(['1'], 'one.pdf')).subscribe();
    const waiting = service.preview(new File(['2'], 'two.pdf')).subscribe();
    waiting.unsubscribe();
    http.expectOne('/api/imports/preview').flush(preview());
    http.expectNone('/api/imports/preview');
  });

  it('gives a preview up when the server has not answered in 150 seconds, and frees the queue', () => {
    vi.useFakeTimers();
    try {
      let failed: unknown;
      service
        .preview(new File(['1'], 'one.pdf'))
        .subscribe({ error: (e: unknown) => (failed = e) });
      service.preview(new File(['2'], 'two.pdf')).subscribe();
      const stuck = http.expectOne('/api/imports/preview');
      vi.advanceTimersByTime(149_000);
      expect(failed).toBeUndefined();
      vi.advanceTimersByTime(2_000);
      expect(failed).toBeInstanceOf(TimeoutError);
      expect(stuck.cancelled).toBe(true);
      http.expectOne('/api/imports/preview').flush(preview());
    } finally {
      vi.useRealTimers();
    }
  });

  it('does not time a file that is still waiting for its turn', () => {
    vi.useFakeTimers();
    try {
      service.preview(new File(['1'], 'one.pdf')).subscribe();
      let failed: unknown;
      service
        .preview(new File(['2'], 'two.pdf'))
        .subscribe({ error: (e: unknown) => (failed = e) });
      vi.advanceTimersByTime(100_000);
      http.expectOne('/api/imports/preview').flush(preview());
      vi.advanceTimersByTime(100_000);
      expect(failed).toBeUndefined();
      http.expectOne('/api/imports/preview').flush(preview());
    } finally {
      vi.useRealTimers();
    }
  });

  describe('importFailure', () => {
    it('says the API did not answer in time for a client timeout', () => {
      const f = importFailure(new TimeoutError());
      expect(f.code).toBe('too_slow');
      expect(f.message).toContain('did not answer in time');
    });

    const fail = (body: unknown, status: number) =>
      new HttpErrorResponse({ error: body, status, statusText: 'x' });

    it('reads the code and message the API sends', () => {
      expect(
        importFailure(fail({ detail: { code: 'bank_mismatch', message: 'Wrong bank.' } }, 409)),
      ).toEqual({
        code: 'bank_mismatch',
        message: 'Wrong bank.',
      });
    });

    it('names a refusal for want of a session, whatever the body says', () => {
      const f = importFailure(fail({ detail: 'Log in first.' }, 401));
      expect(f.code).toBe('not_signed_in');
      expect(f.message).toContain('Not saved');
    });

    it('says the API is not reachable when there was no response', () => {
      const f = importFailure(fail(null, 0));
      expect(f.code).toBe('unreachable');
      expect(f.message).toContain('local API');
    });

    it('falls back to a plain message for anything else', () => {
      expect(importFailure(fail({ detail: [{ msg: 'bad' }] }, 422)).message).toBe(
        'That did not work. Try again.',
      );
      expect(importFailure(fail('boom', 500)).code).toBe('failed');
    });
  });
});
