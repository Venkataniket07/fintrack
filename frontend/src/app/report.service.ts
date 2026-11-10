import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { Subscription, forkJoin, of } from 'rxjs';
import { LoadState } from './accounts.service';
import { importFailure } from './imports.service';
import { MonthTotals, MonthlyReport, ReportSummary } from './models/report';
import { Period } from './shared/period';

// The dates, and the one account when the dashboard is narrowed to it.
function range(from: string, to: string, account: number | null): HttpParams {
  const p = new HttpParams().set('date_from', from).set('date_to', to);
  return account === null ? p : p.set('account_id', account);
}

// The period summary behind the dashboard. Read only: nothing here changes the data.
@Injectable({ providedIn: 'root' })
export class ReportService {
  private readonly http = inject(HttpClient);

  readonly summary = signal<ReportSummary | null>(null);
  readonly state = signal<LoadState>('loading');
  // The API's own words when it refuses the period (bad_range, range_too_long); empty otherwise.
  readonly refusal = signal('');
  private inflight: Subscription | null = null;

  // The period just before, for the change under each figure. None while it loads or when it cannot be read: the
  // page shows its figures without a change then.
  readonly previous = signal<ReportSummary | null>(null);
  private inflightPrevious: Subscription | null = null;

  // The months chart: the months of the range, and the whole months before it when it has fewer than six.
  readonly months = signal<{ before: MonthTotals[]; within: MonthTotals[] } | null>(null);
  readonly monthsState = signal<LoadState>('loading');
  private inflightMonths: Subscription | null = null;

  // Totals for `from` to `to` (ISO dates, both included). `quiet` keeps what is on screen while it loads (and
  // when it fails), for a reload after the user changed rows. A newer call cancels an older one still in
  // flight, so a slow answer never overwrites a fresher one.
  load(from: string, to: string, quiet = false, account: number | null = null) {
    this.inflight?.unsubscribe();
    if (!quiet) this.state.set('loading');
    this.refusal.set('');
    const params = range(from, to, account);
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

  loadPrevious(from: string, to: string, account: number | null = null) {
    this.inflightPrevious?.unsubscribe();
    this.previous.set(null);
    const params = range(from, to, account);
    this.inflightPrevious = this.http.get<ReportSummary>('/api/reports/summary', { params }).subscribe({
      next: (s) => this.previous.set(s),
      error: () => this.previous.set(null),
    });
  }

  // `within` is the range itself; `before` the whole months that fill the chart up to six, or null. Two asks,
  // because the range's first month may count only part of its days and the months before are whole. `quiet`
  // keeps the chart on screen while it loads, and when it fails, for a reload after the user changed rows.
  loadMonths(within: Period, before: Period | null, quiet = false, account: number | null = null) {
    this.inflightMonths?.unsubscribe();
    if (!quiet) this.monthsState.set('loading');
    const ask = (p: Period) =>
      this.http.get<MonthlyReport>('/api/reports/monthly', { params: range(p.from, p.to, account) });
    this.inflightMonths = forkJoin([ask(within), before ? ask(before) : of<MonthlyReport>({ months: [] })]).subscribe({
      next: ([w, b]) => {
        this.months.set({ within: w.months, before: b.months });
        this.monthsState.set('ready');
      },
      error: () => {
        if (quiet) return;
        this.months.set(null);
        this.monthsState.set('error');
      },
    });
  }
}
