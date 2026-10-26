import { HttpClient, HttpErrorResponse, HttpParams } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { Observable, Subscription } from 'rxjs';
import { LoadState } from './accounts.service';
import { importFailure } from './imports.service';
import {
  LinkCandidates,
  SimilarRows,
  Transaction,
  TransactionFilter,
  TransactionPage,
  TransferMark,
} from './models/transaction';

export const PAGE_SIZES = [25, 50, 75, 100] as const;
export const DEFAULT_PAGE_SIZE = 50;
// The category filter's value for rows with no category yet.
export const UNCATEGORISED = '@uncategorised';

export const NO_FILTER: TransactionFilter = {
  account_id: null,
  date_from: '',
  date_to: '',
  category: '',
  flagged: false,
  transfer: '',
};

// The query string for a filter; an unset filter sends nothing.
export function filterParams(
  f: TransactionFilter,
  offset: number,
  size = DEFAULT_PAGE_SIZE,
): HttpParams {
  let p = new HttpParams().set('limit', size).set('offset', offset);
  if (f.account_id !== null) p = p.set('account_id', f.account_id);
  if (f.date_from) p = p.set('date_from', f.date_from);
  if (f.date_to) p = p.set('date_to', f.date_to);
  if (f.category === UNCATEGORISED) p = p.set('uncategorised', true);
  else if (f.category) p = p.set('category', f.category);
  if (f.flagged) p = p.set('flagged', true);
  if (f.transfer) p = p.set('transfer', f.transfer);
  return p;
}

@Injectable({ providedIn: 'root' })
export class TransactionsService {
  private readonly http = inject(HttpClient);

  readonly items = signal<Transaction[]>([]);
  readonly total = signal(0);
  readonly offset = signal(0);
  // Rows per page; kept while the user moves between screens.
  readonly pageSize = signal<number>(DEFAULT_PAGE_SIZE);
  readonly state = signal<LoadState>('loading');
  // The API's reason when a load is refused (for example a start date after the end date).
  readonly problem = signal('');
  private inflight: Subscription | null = null;

  // One page, newest first. `quiet` keeps what is on screen while the page loads. A newer call
  // cancels an older one still in flight, so a slow answer never overwrites a fresher one.
  load(filter: TransactionFilter, offset = 0, quiet = false) {
    this.inflight?.unsubscribe();
    if (!quiet) this.state.set('loading');
    this.inflight = this.http
      .get<TransactionPage>('/api/transactions', { params: filterParams(filter, offset, this.pageSize()) })
      .subscribe({
        next: (page) => {
          this.items.set(page.items);
          this.total.set(page.total);
          this.offset.set(page.offset);
          this.problem.set('');
          this.state.set('ready');
        },
        error: (e: HttpErrorResponse) => {
          if (quiet) return;
          const failure = importFailure(e);
          this.problem.set(failure.code === 'bad_range' ? failure.message : '');
          this.state.set('error');
        },
      });
  }

  // A saved row replaces its old self in the list without reloading it.
  replace(row: Transaction) {
    this.items.update((list) => list.map((t) => (t.id === row.id ? row : t)));
  }

  // A row's transfer mark changes (a link made or undone) without reloading the page.
  setTransfer(id: number, linkId: number | null, status: TransferMark | null) {
    this.items.update((list) =>
      list.map((t) => (t.id === id ? { ...t, transfer_link_id: linkId, transfer_status: status } : t)),
    );
  }

  // The user's choice for one row. It is marked manual; a rules reload never replaces it.
  setCategory(id: number, categoryKey: string): Observable<Transaction> {
    return this.http.patch<Transaction>(`/api/transactions/${id}`, { category_key: categoryKey });
  }

  // Rows the user could link this one to by hand. Reading them links nothing.
  linkCandidates(id: number): Observable<LinkCandidates> {
    return this.http.get<LinkCandidates>(`/api/transactions/${id}/link-candidates`);
  }

  similar(id: number): Observable<SimilarRows> {
    return this.http.get<SimilarRows>(`/api/transactions/${id}/similar`);
  }

  // Only the rows in `ids` change. Refused with code `rows_changed` if any is no longer similar.
  applySimilar(id: number, categoryKey: string, ids: number[]): Observable<{ changed: number }> {
    return this.http.post<{ changed: number }>(`/api/transactions/${id}/similar/apply`, {
      category_key: categoryKey,
      transaction_ids: ids,
    });
  }
}
