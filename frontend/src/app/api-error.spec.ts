import { HttpErrorResponse, HttpHeaders } from '@angular/common/http';
import { TimeoutError } from 'rxjs';
import { describe, expect, it } from 'vitest';
import { apiReason } from './accounts.service';
import { UNREACHABLE, importFailure, refusalMessage, refusalOr } from './api-error';
import { authFailure } from './auth.service';
import { partyReason } from './parties.service';

const BUSY = { code: 'database_busy', message: 'FinTrack is busy with another change. Try again in a moment.' };
const FAULT = { code: 'internal_error', message: 'Something went wrong. Reference 1a2b3c4d5e6f.', request_id: '1a2b3c4d5e6f' };

function failed(status: number, detail?: unknown): HttpErrorResponse {
  return new HttpErrorResponse({ status, error: detail === undefined ? 'down' : { detail } });
}

describe('refusalMessage', () => {
  it('reads a string detail', () => {
    expect(refusalMessage(failed(409, 'Name already used.'))).toBe('Name already used.');
  });

  it('reads the message of a {code, message} detail, the 503 busy and the 500 reference included', () => {
    expect(refusalMessage(failed(409, { code: 'duplicate', message: 'Already there.' }))).toBe('Already there.');
    expect(refusalMessage(failed(503, BUSY))).toBe(BUSY.message);
    expect(refusalMessage(failed(500, FAULT))).toBe(FAULT.message);
  });

  it('has nothing for a list-shaped 422, a plain body, a missing body or something that is not a response', () => {
    expect(refusalMessage(failed(422, [{ loc: ['body'], msg: 'bad', type: 'x' }]))).toBeNull();
    expect(refusalMessage(failed(500))).toBeNull();
    expect(refusalMessage(new HttpErrorResponse({ status: 500 }))).toBeNull();
    expect(refusalMessage(new HttpErrorResponse({ status: 500, error: { detail: { message: 7 } } }))).toBeNull();
    expect(refusalMessage(new Error('x'))).toBeNull();
  });
});

describe('refusalOr', () => {
  it('says could not reach when nothing answered', () => {
    expect(refusalOr(new HttpErrorResponse({ status: 0 }), 'Could not save that.')).toBe(UNREACHABLE);
  });

  it('gives the fallback when the response has no sentence', () => {
    expect(refusalOr(failed(500), 'Could not save that.')).toBe('Could not save that.');
  });
});

describe('the three callers show the API\'s own sentence for a busy database and for a fault', () => {
  it('accounts', () => {
    expect(apiReason(failed(503, BUSY))).toBe(BUSY.message);
    expect(apiReason(failed(500, FAULT))).toBe(FAULT.message);
    expect(apiReason(new HttpErrorResponse({ status: 0 }))).toBe(UNREACHABLE);
  });

  it('people', () => {
    expect(partyReason(failed(503, BUSY))).toBe(BUSY.message);
    expect(partyReason(failed(500, FAULT))).toBe(FAULT.message);
    expect(partyReason(failed(409, 'Already a person.'))).toBe('Already a person.');
    expect(partyReason(new HttpErrorResponse({ status: 0 }))).toBe(UNREACHABLE);
  });

  it('sign-in and settings, which also keep the wait the API asks for', () => {
    const busy = new HttpErrorResponse({ status: 503, error: { detail: BUSY }, headers: new HttpHeaders({ 'Retry-After': '2' }) });
    expect(authFailure(busy, 'Try again.')).toEqual({ message: BUSY.message, wait: 2 });
    expect(authFailure(failed(500, FAULT), 'Try again.')).toEqual({ message: FAULT.message, wait: 0 });
    expect(authFailure(failed(500), 'Try again.')).toEqual({ message: 'Try again.', wait: 0 });
  });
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
