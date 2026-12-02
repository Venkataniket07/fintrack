import { HttpClient } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';

export interface WaitingCounts {
  recurring: number; // suggested series not yet confirmed
  transfers: number; // suggested transfers not yet confirmed
  people: number; // payees offered for a merge and not kept apart
}

/** The count of suggestions that wait on a page, 0 for a page that has none. */
export function waitingFor(counts: WaitingCounts, path: string): number {
  return path === 'recurring'
    ? counts.recurring
    : path === 'transfers'
      ? counts.transfers
      : path === 'people'
        ? counts.people
        : 0;
}

const NONE: WaitingCounts = { recurring: 0, transfers: 0, people: 0 };

// What waits for a decision, for the sidebar. Only the app shell starts it, so the services that call `load` after
// a decision cost nothing where there is no sidebar (and no session).
@Injectable({ providedIn: 'root' })
export class WaitingService {
  private readonly http = inject(HttpClient);
  private started = false;
  private reading = false;
  private again = false;

  readonly counts = signal<WaitingCounts>(NONE);

  start() {
    this.started = true;
  }

  stop() {
    this.started = false;
    this.counts.set(NONE);
  }

  // A failed read keeps the last counts: a count that is a little old is better than none. The count is slow on
  // a big history, so a call that comes while a read is out waits for it and asks once more, not once per call.
  // `join`: a page load or a login, which changes nothing the read out now would miss, so it takes that read's answer
  // instead of asking once more. A decision does not join: the read out may have started before it.
  load(join = false) {
    if (!this.started) return;
    if (this.reading) {
      if (!join) this.again = true;
      return;
    }
    this.reading = true;
    this.again = false;
    this.http.get<WaitingCounts>('/api/waiting').subscribe({
      next: (c) => {
        if (this.started)
          this.counts.set({ recurring: c.recurring, transfers: c.transfers, people: c.people });
        this.done();
      },
      error: () => this.done(),
    });
  }

  private done() {
    this.reading = false;
    if (this.again) this.load();
  }
}
