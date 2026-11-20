import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { Observable, Subscription, tap } from 'rxjs';
import { LoadState } from './accounts.service';
import {
  ManualLinkBody,
  MatchResult,
  MissedAnswerBody,
  MissedUndoBody,
  MissedAnswerResult,
  MissedPage,
  OwnPayee,
  OwnPayeeAnswered,
  OwnPayeeList,
  TransferCounts,
  TransferLink,
  TransferPage,
  TransferStatus,
} from './models/transfer';
import { WaitingService } from './waiting.service';

export const TRANSFER_PAGE_SIZE = 50;
const NO_COUNTS: TransferCounts = { suggested: 0, confirmed: 0, rejected: 0 };

// Links between the user's own accounts. Nothing here decides for the user: the matcher only suggests, and
// each of confirm, reject, unlink and restore is one call the user's click makes.
@Injectable({ providedIn: 'root' })
export class TransfersService {
  private readonly http = inject(HttpClient);
  private readonly waiting = inject(WaitingService);

  readonly items = signal<TransferLink[]>([]);
  readonly total = signal(0);
  readonly offset = signal(0);
  readonly counts = signal<TransferCounts>(NO_COUNTS);
  // When transfers were last searched for, ISO 8601 UTC; null before the first search.
  readonly lastChecked = signal<string | null>(null);
  readonly state = signal<LoadState>('loading');
  private inflight: Subscription | null = null;

  // The pairs the user is asked about once. Kept apart from the links above: it has its own list and state.
  readonly misses = signal<MissedPage>({ items: [], answered: 0, size: 0 });
  readonly missesState = signal<LoadState>('loading');
  private missesInflight: Subscription | null = null;

  // The payees the user is asked about ("is this you?"), apart from the links.
  readonly ownPayees = signal<OwnPayee[]>([]);
  readonly ownPayeeState = signal<LoadState>('loading');
  private ownPayeeInflight: Subscription | null = null;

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
        this.lastChecked.set(page.last_checked);
        this.state.set('ready');
      },
      error: () => {
        if (!quiet) this.state.set('error');
      },
    });
  }

  // `quiet` keeps what is on screen while it loads, like `load`.
  loadMisses(quiet = false) {
    this.missesInflight?.unsubscribe();
    if (!quiet) this.missesState.set('loading');
    this.missesInflight = this.http.get<MissedPage>('/api/transfers/possible-misses').subscribe({
      next: (page) => {
        this.misses.set(page);
        this.missesState.set('ready');
      },
      error: () => {
        if (!quiet) this.missesState.set('error');
      },
    });
  }

  // "yes" links the pair by hand and confirms it (undo it from Confirmed); "no" hides the pair until `undoMiss`.
  answerMiss(body: MissedAnswerBody): Observable<MissedAnswerResult> {
    return this.http.post<MissedAnswerResult>('/api/transfers/possible-misses/answer', body);
  }

  // Takes a "no" back: the pair can be asked about again. The caller reads the list again.
  undoMiss(body: MissedUndoBody): Observable<{ answered: number }> {
    return this.http.post<{ answered: number }>('/api/transfers/possible-misses/answer/undo', body);
  }

  // `quiet` keeps what is on screen while it loads, like `load`.
  loadOwnPayees(quiet = false) {
    this.ownPayeeInflight?.unsubscribe();
    if (!quiet) this.ownPayeeState.set('loading');
    this.ownPayeeInflight = this.http.get<OwnPayeeList>('/api/transfers/own-payees').subscribe({
      next: (list) => {
        this.ownPayees.set(list.items);
        this.ownPayeeState.set('ready');
      },
      error: () => {
        if (!quiet) this.ownPayeeState.set('error');
      },
    });
  }

  // "yes" marks the payee as the user's own and "no" is kept (the answer carries what undoes either). The payee
  // leaves the list only once the answer is saved; the caller shows a refusal.
  answerOwnPayee(payeeId: number, answer: 'yes' | 'no'): Observable<OwnPayeeAnswered> {
    return this.http
      .post<OwnPayeeAnswered>('/api/transfers/own-payees/answer', { payee_id: payeeId, answer })
      .pipe(tap(() => this.ownPayees.update((list) => list.filter((o) => o.payee_id !== payeeId))));
  }

  // Takes a payee's "no" back by the UPI IDs it was kept for. The caller reads the list again.
  undoOwnPayeeNo(aliasIds: number[]): Observable<{ restored: number }> {
    return this.http.post<{ restored: number }>('/api/transfers/own-payees/answer/undo', { alias_ids: aliasIds });
  }

  // Look for new suggestions. Nothing is confirmed.
  match(): Observable<MatchResult> {
    return this.http.post<MatchResult>('/api/transfers/match', null).pipe(tap(() => this.waiting.load()));
  }

  confirm(id: number): Observable<TransferLink> {
    return this.http.post<TransferLink>(`/api/transfers/${id}/confirm`, null).pipe(tap(() => this.waiting.load()));
  }

  // Remembered: the matcher does not offer this pair again, until it is restored.
  reject(id: number): Observable<TransferLink> {
    return this.http.post<TransferLink>(`/api/transfers/${id}/reject`, null).pipe(tap(() => this.waiting.load()));
  }

  // A matcher link goes back to being a suggestion (`link` is it); one made by hand is removed (`link` null).
  unlink(id: number): Observable<{ link: TransferLink | null }> {
    return this.http.post<{ link: TransferLink | null }>(`/api/transfers/${id}/unlink`, null).pipe(tap(() => this.waiting.load()));
  }

  restore(id: number): Observable<TransferLink> {
    return this.http.post<TransferLink>(`/api/transfers/${id}/restore`, null).pipe(tap(() => this.waiting.load()));
  }

  // The user's own link, confirmed at once. Refused with `already_linked` while the row is in another link.
  linkManually(body: ManualLinkBody): Observable<TransferLink> {
    return this.http.post<TransferLink>('/api/transfers', body).pipe(tap(() => this.waiting.load()));
  }
}
