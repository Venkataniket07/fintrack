import { HttpClient, HttpErrorResponse, HttpParams } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { Observable, Subscription, map } from 'rxjs';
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
  direction: '',
  kind: '',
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
  if (f.direction) p = p.set('direction', f.direction);
  if (f.kind) p = p.set('kind', f.kind);
  if (f.party_id != null) p = p.set('party_id', f.party_id);
  if (f.involving_id != null) p = p.set('involving_id', f.involving_id);
  const words = (f.q ?? '').trim().split(/\s+/).join(' ');
  if (words) p = p.set('q', words);
  return p;
}

// Rows per page, kept while the user moves between screens: every list (the page, and each dashboard
// dialog) has its own TransactionsService, so the choice lives here.
@Injectable({ providedIn: 'root' })
export class ListPrefs {
  readonly pageSize = signal<number>(DEFAULT_PAGE_SIZE);
}

// One list's rows and page. Root-provided for the services that read it; TxList provides its own, so each
// list keeps its own page.
@Injectable({ providedIn: 'root' })
export class TransactionsService {
  private readonly http = inject(HttpClient);

  readonly items = signal<Transaction[]>([]);
  readonly total = signal(0);
  readonly offset = signal(0);
  readonly pageSize = inject(ListPrefs).pageSize;
  readonly pageCount = computed(() => Math.max(1, Math.ceil(this.total() / this.pageSize())));
  readonly pageNumber = computed(() => Math.floor(this.offset() / this.pageSize()) + 1);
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

  // How many rows a filter keeps, without loading them.
  count(filter: TransactionFilter): Observable<number> {
    return this.http
      .get<TransactionPage>('/api/transactions', { params: filterParams(filter, 0, 1) })
      .pipe(map((page) => page.total));
  }

  // One page of a payee's rows, newest first, apart from the list this service holds.
  payeeRows(partyId: number, size: number, offset: number): Observable<TransactionPage> {
    return this.http.get<TransactionPage>('/api/transactions', {
      params: filterParams({ ...NO_FILTER, party_id: partyId }, offset, size),
    });
  }

  // One page of the rows that name a party as payee or as person, newest first: what its row count adds up.
  partyRows(partyId: number, size: number, offset: number): Observable<TransactionPage> {
    return this.http.get<TransactionPage>('/api/transactions', {
      params: filterParams({ ...NO_FILTER, involving_id: partyId }, offset, size),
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

  // The user's note for one row; null clears it.
  setNote(id: number, note: string | null): Observable<Transaction> {
    return this.http.patch<Transaction>(`/api/transactions/${id}`, { note });
  }

  // The person the row went to or came from; null clears it. Totals stay by category.
  setPerson(id: number, personId: number | null): Observable<Transaction> {
    return this.http.patch<Transaction>(`/api/transactions/${id}`, { person_id: personId });
  }

  // Rows that look like this one, for a category (the default) or for a person.
  similar(id: number, kind: 'category' | 'person' = 'category'): Observable<SimilarRows> {
    const params = kind === 'person' ? new HttpParams().set('for', 'person') : undefined;
    return this.http.get<SimilarRows>(`/api/transactions/${id}/similar`, { params });
  }

  // Only the rows in `ids` change. Refused with code `rows_changed` if any is no longer similar.
  applySimilar(id: number, categoryKey: string, ids: number[]): Observable<{ changed: number }> {
    return this.http.post<{ changed: number }>(`/api/transactions/${id}/similar/apply`, {
      category_key: categoryKey,
      transaction_ids: ids,
    });
  }

  // Same, for a person. Refused with code `rows_changed` if any row is no longer similar.
  applySimilarPerson(id: number, personId: number, ids: number[]): Observable<{ changed: number }> {
    return this.http.post<{ changed: number }>(`/api/transactions/${id}/similar/apply`, {
      person_id: personId,
      transaction_ids: ids,
    });
  }
}
