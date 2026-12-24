import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { Subscription, forkJoin, of } from 'rxjs';
import { LoadState } from './load-state';
import { importFailure } from './api-error';
import { MonthTotals, MonthlyReport, ReportSummary } from './models/report';
import { Period } from './shared/period';

// "14:32", the local time of a read, for the note that figures on screen are older than the last attempt.
const clock = (): string => {
  const t = new Date();
  return `${String(t.getHours()).padStart(2, '0')}:${String(t.getMinutes()).padStart(2, '0')}`;
};

// What the figures on screen were read for.
export interface Loaded {
  from: string;
  to: string;
  account: number | null;
  at: string;
}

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
  // When and for what the figures on screen were last read, and whether a reload since then failed. A failed reload
  // keeps the figures (they are older, not wrong), so the page says when they are from; a first or changed read that
  // fails keeps nothing, and the page shows the failure alone.
  readonly loaded = signal<Loaded | null>(null);
  readonly refreshFailed = signal(false);

  // The period just before, for the change under each figure. None while it loads or when it cannot be read: the
  // page shows its figures without a change then.
  readonly previous = signal<ReportSummary | null>(null);
  readonly previousState = signal<LoadState>('loading');
  private inflightPrevious: Subscription | null = null;

  // The months chart: the months of the range, and the whole months before it when it has fewer than six.
  readonly months = signal<{ before: MonthTotals[]; within: MonthTotals[] } | null>(null);
  readonly monthsState = signal<LoadState>('loading');
  readonly monthsRefreshFailed = signal(false);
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
        this.refreshFailed.set(false);
        this.loaded.set({ from, to, account, at: clock() });
      },
      error: (e) => {
        if (quiet) {
          this.refreshFailed.set(this.summary() !== null);
          return;
        }
        this.loaded.set(null);
        this.refreshFailed.set(false);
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

  // `quiet` keeps the figure on screen while it is read again; a failure still drops it, as it would be out of date.
  loadPrevious(from: string, to: string, account: number | null = null, quiet = false) {
    this.inflightPrevious?.unsubscribe();
    if (!quiet) {
      this.previous.set(null);
      this.previousState.set('loading');
    }
    const params = range(from, to, account);
    this.inflightPrevious = this.http.get<ReportSummary>('/api/reports/summary', { params }).subscribe({
      next: (s) => {
        this.previous.set(s);
        this.previousState.set('ready');
      },
      error: () => {
        this.previous.set(null);
        this.previousState.set('error');
      },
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
        this.monthsRefreshFailed.set(false);
      },
      error: () => {
        if (quiet) {
          this.monthsRefreshFailed.set(this.months() !== null);
          return;
        }
        this.monthsRefreshFailed.set(false);
        this.months.set(null);
        this.monthsState.set('error');
      },
    });
  }
}
