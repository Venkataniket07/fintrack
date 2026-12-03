import { HttpErrorResponse, HttpInterceptorFn, HttpResponse } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { tap } from 'rxjs';
import { refusalMessage } from './api-error';

// The sentence of the server's own `{code, message}` answer. A bare string (a proxy's "down", a framework's detail) is
// not written for the person, so it is left out and stays in the response for the network tab.
function faultSentence(e: HttpErrorResponse): string | null {
  const detail = (e.error as { detail?: unknown } | null)?.detail;
  return detail !== null && typeof detail === 'object' ? refusalMessage(e) : null;
}

const FRESH_MS = 15_000;

// The last failure the API gave, so a list that could not load can say why when the API said ("busy, try again", or a
// fault with its reference) instead of always blaming a stopped API. It is dropped after a good answer and after 15
// seconds, so an old failure is not blamed for a new one.
@Injectable({ providedIn: 'root' })
export class ApiFault {
  private last: { sentence: string; at: number } | null = null;

  note(e: HttpErrorResponse) {
    const sentence = e.status >= 500 ? faultSentence(e) : null;
    this.last = sentence ? { sentence, at: Date.now() } : null;
  }

  succeeded() {
    this.last = null;
  }

  // What follows "Could not load X.": the API's sentence when it gave one, otherwise the old advice.
  hint(retry = true): string {
    if (this.last && Date.now() - this.last.at <= FRESH_MS) {
      return retry ? `${this.last.sentence} Try again.` : this.last.sentence;
    }
    return retry ? 'Check that the local API is running, then try again.' : 'Check that the local API is running.';
  }
}

export const faultInterceptor: HttpInterceptorFn = (req, next) => {
  const fault = inject(ApiFault);
  return next(req).pipe(
    tap({
      next: (event) => {
        if (event instanceof HttpResponse) fault.succeeded();
      },
      error: (e: unknown) => {
        if (e instanceof HttpErrorResponse) fault.note(e);
      },
    }),
  );
};
