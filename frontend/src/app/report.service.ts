import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { Subscription } from 'rxjs';
import { LoadState } from './accounts.service';
import { importFailure } from './imports.service';
import { ReportSummary } from './models/report';

// The period summary behind the dashboard. Read only: nothing here changes the data.
@Injectable({ providedIn: 'root' })
export class ReportService {
  private readonly http = inject(HttpClient);

  readonly summary = signal<ReportSummary | null>(null);
  readonly state = signal<LoadState>('loading');
  // The API's own words when it refuses the period (bad_range, range_too_long); empty otherwise.
  readonly refusal = signal('');
  private inflight: Subscription | null = null;

  // Totals for `from` to `to` (ISO dates, both included). `quiet` keeps what is on screen while it loads (and
  // when it fails), for a reload after the user changed rows. A newer call cancels an older one still in
  // flight, so a slow answer never overwrites a fresher one.
  load(from: string, to: string, quiet = false) {
    this.inflight?.unsubscribe();
    if (!quiet) this.state.set('loading');
    this.refusal.set('');
    const params = new HttpParams().set('date_from', from).set('date_to', to);
    this.inflight = this.http.get<ReportSummary>('/api/reports/summary', { params }).subscribe({
      next: (s) => {
        this.summary.set(s);
        this.state.set('ready');
      },
      error: (e) => {
        if (quiet) return;
        this.summary.set(null); // never show the totals of another period under a refusal
        if (e.status === 400) {
          this.refusal.set(importFailure(e).message);
          this.state.set('ready');
        } else {
          this.state.set('error');
        }
      },
    });
  }
}
