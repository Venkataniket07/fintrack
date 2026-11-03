import { HttpClient } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';

export interface WaitingCounts {
  recurring: number; // suggested series not yet confirmed
  transfers: number; // suggested transfers not yet confirmed
  people: number; // payees offered for a merge and not kept apart
}

const NONE: WaitingCounts = { recurring: 0, transfers: 0, people: 0 };

// What waits for a decision, for the sidebar. Only the app shell starts it, so the services that call `load` after
// a decision cost nothing where there is no sidebar (and no session).
@Injectable({ providedIn: 'root' })
export class WaitingService {
  private readonly http = inject(HttpClient);
  private started = false;

  readonly counts = signal<WaitingCounts>(NONE);

  start() {
    this.started = true;
  }

  stop() {
    this.started = false;
    this.counts.set(NONE);
  }

  // A failed read keeps the last counts: a count that is a little old is better than none.
  load() {
    if (!this.started) return;
    this.http.get<WaitingCounts>('/api/waiting').subscribe({
      next: (c) => this.counts.set({ recurring: c.recurring, transfers: c.transfers, people: c.people }),
      error: () => undefined,
    });
  }
}
