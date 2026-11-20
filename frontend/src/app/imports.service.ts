import { HttpClient, HttpErrorResponse, HttpParams } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import {
  Observable,
  Subject,
  TimeoutError,
  catchError,
  concatMap,
  exhaustMap,
  first,
  map,
  of,
  take,
  timeout,
  timer,
} from 'rxjs';
import {
  CommitBody,
  CommitResult,
  ImportFailure,
  ImportSteps,
  Preview,
  StepsStatus,
} from './models/import';

// The server gives a read up after 120 seconds and says why; this is a little longer, so that answer arrives first and
// only a server that has stopped answering is cut off here.
const PREVIEW_TIMEOUT_MS = 150_000;

// How often the steps after an import are asked about, and for how long (400 asks is about ten minutes).
const STEPS_FIRST_MS = 1000;
const STEPS_EVERY_MS = 1500;
const STEPS_MAX_ASKS = 400;

@Injectable({ providedIn: 'root' })
export class ImportsService {
  private readonly http = inject(HttpClient);
  // Previews wait here so only one parse runs at a time, in the order asked.
  private readonly turns = new Subject<Observable<void>>();
  // Counts the times statements were imported, so the page on screen can read what they changed.
  readonly version = signal(0);

  constructor() {
    this.turns.pipe(concatMap((run) => run)).subscribe();
  }

  // Parse and check one file. Nothing is written; the result is held under its token. The password is
  // sent for this request only.
  preview(file: File, password?: string, bank?: string): Observable<Preview> {
    const form = new FormData();
    form.append('file', file);
    if (password) form.append('password', password);
    if (bank) form.append('bank', bank);
    return this.inTurn(
      this.http.post<Preview>('/api/imports/preview', form).pipe(timeout(PREVIEW_TIMEOUT_MS)),
    );
  }

  // The held preview again, matched against the accounts as they are now, optionally for another bank.
  refresh(token: string, bank?: string): Observable<Preview> {
    const params = bank ? new HttpParams().set('bank', bank) : undefined;
    return this.http.get<Preview>(`/api/imports/preview/${encodeURIComponent(token)}`, { params });
  }

  imported() {
    this.version.update((n) => n + 1);
  }

  commit(body: CommitBody): Observable<CommitResult> {
    return this.http.post<CommitResult>('/api/imports/commit', body);
  }

  // Waits for the steps after an import (payees, suggestions) to stop running and says how they ended. A server that cannot
  // be asked, or an import that is gone, ends it as done: the page reads again either way.
  afterSteps(importId: number): Observable<StepsStatus> {
    return timer(STEPS_FIRST_MS, STEPS_EVERY_MS).pipe(
      take(STEPS_MAX_ASKS),
      exhaustMap(() => this.http.get<ImportSteps>(`/api/imports/${importId}/steps`)),
      first((s) => s.status !== 'running', { status: 'done' as StepsStatus }),
      map((s) => s.status),
      catchError(() => of<StepsStatus>('done')),
    );
  }

  // Run `request` after the ones asked before it have finished, whether they worked or not. One that is
  // abandoned before its turn is skipped; one abandoned while it runs is cancelled (the browser drops the connection,
  // which stops the server reading the file) and the next one starts.
  private inTurn<T>(request: Observable<T>): Observable<T> {
    return new Observable<T>((subscriber) => {
      let abandoned = false;
      let end: (() => void) | undefined;
      this.turns.next(
        new Observable<void>((turn) => {
          if (abandoned) {
            turn.complete();
            return undefined;
          }
          const inner = request.subscribe({
            next: (value) => subscriber.next(value),
            error: (e: unknown) => {
              subscriber.error(e);
              turn.complete();
            },
            complete: () => {
              subscriber.complete();
              turn.complete();
            },
          });
          end = () => {
            inner.unsubscribe();
            turn.complete();
          };
          return () => inner.unsubscribe();
        }),
      );
      return () => {
        abandoned = true;
        end?.();
      };
    });
  }
}

// The API's refusal as {code, message}, or a plain one when it sent none.
export function importFailure(e: HttpErrorResponse | TimeoutError): ImportFailure {
  if (e instanceof TimeoutError) {
    return {
      code: 'too_slow',
      message: 'The local API did not answer in time. Remove this file and try it again.',
    };
  }
  if (e.status === 0) {
    return {
      code: 'unreachable',
      message: 'Could not reach the local API. Check that it is running, then try again.',
    };
  }
  if (e.status === 401)
    return { code: 'not_signed_in', message: 'Not saved. Log in, then try again.' };
  const detail = (e.error as { detail?: unknown } | null)?.detail;
  if (detail && typeof detail === 'object' && 'code' in detail && 'message' in detail) {
    const { code, message } = detail as ImportFailure;
    if (typeof code === 'string' && typeof message === 'string') return { code, message };
  }
  return { code: 'failed', message: 'That did not work. Try again.' };
}
