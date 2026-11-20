import { HttpErrorResponse } from '@angular/common/http';
import { TimeoutError } from 'rxjs';
import { ImportFailure } from './models/import';

export const UNREACHABLE = 'Could not reach the local API. Check that it is running, then try again.';

// The API's plain sentence for a refusal, from whichever shape carries it: a string `detail`, or `{code, message}` (the
// 503 "busy" and the 500 with its reference come this way). Null when the response has none, such as a list-shaped 422.
export function refusalMessage(e: unknown): string | null {
  if (!(e instanceof HttpErrorResponse)) return null;
  const detail = (e.error as { detail?: unknown } | null)?.detail;
  if (typeof detail === 'string') return detail;
  const message = (detail as { message?: unknown } | null | undefined)?.message;
  return typeof message === 'string' ? message : null;
}

// The refusal's sentence, "could not reach" when nothing answered, otherwise `fallback`.
export function refusalOr(e: unknown, fallback: string): string {
  if (e instanceof HttpErrorResponse && e.status === 0) return UNREACHABLE;
  return refusalMessage(e) ?? fallback;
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
