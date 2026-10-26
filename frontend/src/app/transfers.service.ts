import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { Observable, Subscription } from 'rxjs';
import { LoadState } from './accounts.service';
import { ManualLinkBody, MatchResult, TransferCounts, TransferLink, TransferPage, TransferStatus } from './models/transfer';

export const TRANSFER_PAGE_SIZE = 50;
const NO_COUNTS: TransferCounts = { suggested: 0, confirmed: 0, rejected: 0 };

// Links between the user's own accounts. Nothing here decides for the user: the matcher only suggests, and
// each of confirm, reject, unlink and restore is one call the user's click makes.
@Injectable({ providedIn: 'root' })
export class TransfersService {
  private readonly http = inject(HttpClient);

  readonly items = signal<TransferLink[]>([]);
  readonly total = signal(0);
  readonly offset = signal(0);
  readonly counts = signal<TransferCounts>(NO_COUNTS);
  readonly state = signal<LoadState>('loading');
  private inflight: Subscription | null = null;

  // One page of the links with `status`, newest first. `quiet` keeps what is on screen while it loads. A newer
  // call cancels an older one still in flight, so a slow answer never overwrites a fresher one.
  load(status: TransferStatus, offset = 0, quiet = false) {
    this.inflight?.unsubscribe();
    if (!quiet) this.state.set('loading');
    const params = new HttpParams().set('status', status).set('limit', TRANSFER_PAGE_SIZE).set('offset', offset);
    this.inflight = this.http.get<TransferPage>('/api/transfers', { params }).subscribe({
      next: (page) => {
        this.items.set(page.items);
        this.total.set(page.total);
        this.offset.set(page.offset);
        this.counts.set(page.counts);
        this.state.set('ready');
      },
      error: () => {
        if (!quiet) this.state.set('error');
      },
    });
  }

  // Look for new suggestions. Nothing is confirmed.
  match(): Observable<MatchResult> {
    return this.http.post<MatchResult>('/api/transfers/match', null);
  }

  confirm(id: number): Observable<TransferLink> {
    return this.http.post<TransferLink>(`/api/transfers/${id}/confirm`, null);
  }

  // Remembered: the matcher does not offer this pair again, until it is restored.
  reject(id: number): Observable<TransferLink> {
    return this.http.post<TransferLink>(`/api/transfers/${id}/reject`, null);
  }

  // A matcher link goes back to being a suggestion (`link` is it); one made by hand is removed (`link` null).
  unlink(id: number): Observable<{ link: TransferLink | null }> {
    return this.http.post<{ link: TransferLink | null }>(`/api/transfers/${id}/unlink`, null);
  }

  restore(id: number): Observable<TransferLink> {
    return this.http.post<TransferLink>(`/api/transfers/${id}/restore`, null);
  }

  // The user's own link, confirmed at once. Refused with `already_linked` while the row is in another link.
  linkManually(body: ManualLinkBody): Observable<TransferLink> {
    return this.http.post<TransferLink>('/api/transfers', body);
  }
}
