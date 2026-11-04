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
  readonly state = signal<LoadState>('loading');
  private inflight: Subscription | null = null;

  // `quiet` keeps what is on screen while it loads. A newer call cancels an older one still in flight.
  load(quiet = false) {
    this.inflight?.unsubscribe();
    if (!quiet) this.state.set('loading');
    this.inflight = this.http.get<SeriesList>('/api/recurring').subscribe({
      next: (list) => {
        this.items.set(list.items);
        this.state.set('ready');
      },
      error: () => {
        if (!quiet) this.state.set('error');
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
          this.items.update((list) => list.map((x) => (x.id === s.id ? s : x)));
          this.waiting.load();
        }),
      );
  }
}
