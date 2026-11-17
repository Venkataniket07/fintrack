import { HttpClient } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { Observable, Subscription, tap } from 'rxjs';
import { LoadState } from './accounts.service';
import { Found, Series, SeriesList } from './models/recurring';
import { WaitingService } from './waiting.service';

// Payments that repeat, as the detector found them. It only suggests: each confirm and dismiss is one call the
// user's click makes, and the server answers with the series as it now stands (next due, missed, drift).
@Injectable({ providedIn: 'root' })
export class RecurringService {
  private readonly http = inject(HttpClient);
  private readonly waiting = inject(WaitingService);

  readonly items = signal<Series[]>([]);
  readonly total = signal(0); // how many there are in all; the list holds the pages fetched so far
  readonly state = signal<LoadState>('loading');
  readonly loadingMore = signal(false);
  readonly moreFailed = signal(false);
  private inflight: Subscription | null = null;
  private moreInflight: Subscription | null = null;
  // Decisions since the list was loaded. One moves a series to a later group, so every page after it shifts a place.
  private decided = 0;

  // `quiet` keeps what is on screen while it loads. A newer call cancels an older one still in flight.
  load(quiet = false) {
    this.inflight?.unsubscribe();
    this.moreInflight?.unsubscribe();
    this.loadingMore.set(false);
    this.moreFailed.set(false);
    this.decided = 0;
    if (!quiet) this.state.set('loading');
    this.inflight = this.http.get<SeriesList>('/api/recurring').subscribe({
      next: (list) => {
        this.items.set(list.items);
        this.total.set(list.total);
        this.state.set('ready');
      },
      error: () => {
        if (!quiet) this.state.set('error');
      },
    });
  }

  // The next page. It starts a place early for each decision made since the list was loaded, because that many series
  // moved down the order; the ones already on screen are kept as they are.
  more() {
    if (this.loadingMore() || this.items().length >= this.total()) return;
    this.loadingMore.set(true);
    this.moreFailed.set(false);
    const offset = Math.max(0, this.items().length - this.decided);
    this.moreInflight = this.http.get<SeriesList>('/api/recurring', { params: { offset } }).subscribe({
      next: (page) => {
        this.items.update((list) => [...list, ...page.items.filter((p) => !list.some((s) => s.id === p.id))]);
        this.total.set(page.total);
        this.loadingMore.set(false);
      },
      error: () => {
        this.loadingMore.set(false);
        this.moreFailed.set(true);
      },
    });
  }

  // Look for repeats among the rows imported so far; it suggests and never confirms. The list is read again after.
  find(): Observable<Found> {
    return this.http.post<Found>('/api/recurring/find', null).pipe(
      tap(() => {
        this.load(true);
        this.waiting.load();
      }),
    );
  }

  confirm(id: number): Observable<Series> {
    return this.decide(id, 'confirm');
  }

  // Kept, so the detector does not suggest it again.
  dismiss(id: number): Observable<Series> {
    return this.decide(id, 'dismiss');
  }

  private decide(id: number, verb: 'confirm' | 'dismiss'): Observable<Series> {
    return this.http
      .post<Series>(`/api/recurring/${id}/${verb}`, null)
      .pipe(
        tap((s) => {
          this.decided++;
          this.items.update((list) => list.map((x) => (x.id === s.id ? s : x)));
          this.waiting.load();
        }),
      );
  }
}
