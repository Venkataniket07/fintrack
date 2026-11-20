import { HttpErrorResponse } from '@angular/common/http';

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
