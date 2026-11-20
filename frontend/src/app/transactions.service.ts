import { HttpClient, HttpErrorResponse, HttpParams } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { Observable, Subscription, map } from 'rxjs';
import { LoadState } from './accounts.service';
import { importFailure } from './imports.service';
import {
  Applied,
  Earlier,
  LinkCandidates,
  SimilarRows,
  Transaction,
  TransactionFilter,
  TransactionPage,
  TransferMark,
} from './models/transaction';

// Rows asked for at a time: the first rows of a list, and each Show more.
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

// One list's rows. Root-provided for the services that read it; TxList provides its own, so each list keeps its own
// rows. The list starts at the newest row and grows by Show more: the rows already shown stay where they are.
@Injectable({ providedIn: 'root' })
export class TransactionsService {
  private readonly http = inject(HttpClient);

  readonly items = signal<Transaction[]>([]);
  readonly total = signal(0);
  readonly remaining = computed(() => Math.max(0, this.total() - this.items().length));
  readonly state = signal<LoadState>('loading');
  // Asking for more rows: the ones on screen stay whatever the answer.
  readonly moreState = signal<'idle' | 'loading' | 'error'>('idle');
  // The API's reason when a load is refused (for example a start date after the end date).
  readonly problem = signal('');
  private inflight: Subscription | null = null;
  private moreInflight: Subscription | null = null;
  // Rows on screen that were edited in place since the list was loaded. An edited row stays shown even if it no
  // longer matches the filter, so the server's list can be shorter than the screen's by that many rows.
  private readonly edited = new Set<number>();

  // The first `size` rows, newest first. `quiet` keeps what is on screen while they load. A newer call cancels an
  // older one still in flight, so a slow answer never overwrites a fresher one.
  load(filter: TransactionFilter, quiet = false, size = DEFAULT_PAGE_SIZE) {
    this.inflight?.unsubscribe();
    this.moreInflight?.unsubscribe();
    this.moreState.set('idle');
    if (!quiet) this.state.set('loading');
    this.inflight = this.http
      .get<TransactionPage>('/api/transactions', { params: filterParams(filter, 0, size) })
      .subscribe({
        next: (page) => {
          this.items.set(page.items);
          this.edited.clear();
          this.total.set(page.total);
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

  // The next rows after those on screen, added below them. It starts one row early for each row edited on screen and
  // asks for as many more, so an edited row that left the filter does not make it step over a row; a row that is
  // asked for again, or that moved into the rows already shown while the list was open, is not added twice.
  loadMore(filter: TransactionFilter) {
    if (this.moreState() === 'loading') return;
    this.moreState.set('loading');
    const back = Math.min(this.edited.size, this.items().length);
    this.moreInflight = this.http
      .get<TransactionPage>('/api/transactions', {
        params: filterParams(filter, this.items().length - back, DEFAULT_PAGE_SIZE + this.edited.size),
      })
      .subscribe({
        next: (page) => {
          const shown = new Set(this.items().map((t) => t.id));
          this.items.update((list) => [...list, ...page.items.filter((t) => !shown.has(t.id))]);
          this.total.set(page.total);
          this.moreState.set('idle');
        },
        error: () => this.moreState.set('error'),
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

  // The latest saved copy of each row, for the lists of a payee's rows: they are fetched on their own, so a row
  // that is not in `items` is not refreshed by `replace` and would reopen as it was fetched.
  readonly saved = signal<ReadonlyMap<number, Transaction>>(new Map());

  // A saved row replaces its old self in the list without reloading it.
  replace(row: Transaction) {
    this.markEdited(row.id);
    this.items.update((list) => list.map((t) => (t.id === row.id ? row : t)));
    this.saved.update((m) => new Map(m).set(row.id, row));
  }

  private markEdited(id: number) {
    if (this.items().some((t) => t.id === id)) this.edited.add(id);
  }

  // The row as last saved here, or as given when it has not been saved.
  latest(row: Transaction): Transaction {
    return this.saved().get(row.id) ?? row;
  }

  // A row's transfer mark changes (a link made or undone) without reloading the page.
  setTransfer(id: number, linkId: number | null, status: TransferMark | null) {
    this.markEdited(id);
    this.items.update((list) =>
      list.map((t) => (t.id === id ? { ...t, transfer_link_id: linkId, transfer_status: status } : t)),
    );
  }

  // The user's choice for one row. It is marked manual; a rules reload never replaces it.
  setCategory(id: number, categoryKey: string): Observable<Transaction> {
    return this.http.patch<Transaction>(`/api/transactions/${id}`, { category_key: categoryKey });
  }

  // Gives a row whose category the user chose back to the rules: the answer is the row with what they say now.
  automaticCategory(id: number): Observable<Transaction> {
    return this.http.post<Transaction>(`/api/transactions/${id}/category/automatic`, null);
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

  // Rows that look like this one, for a category (the default) or for a person. The rows the user set by hand are
  // included, each saying so in its category_source (or person_source), so they can be changed on purpose.
  similar(id: number, kind: 'category' | 'person' = 'category'): Observable<SimilarRows> {
    let params = new HttpParams();
    if (kind === 'person') params = params.set('for', 'person');
    return this.http.get<SimilarRows>(`/api/transactions/${id}/similar`, {
      params: params.set('include_manual', 'true'),
    });
  }

  // Only the rows in `ids` change, and the rows in `handSetIds` (set by hand before) because the user ticked them.
  // Refused with code `rows_changed` if any is no longer similar.
  applySimilar(id: number, categoryKey: string, ids: number[], handSetIds: number[] = []): Observable<Applied> {
    return this.http.post<Applied>(`/api/transactions/${id}/similar/apply`, {
      category_key: categoryKey,
      transaction_ids: ids,
      ...(handSetIds.length > 0 ? { hand_set_ids: handSetIds } : {}),
    });
  }

  // Same, for a person. Refused with code `rows_changed` if any row is no longer similar.
  applySimilarPerson(id: number, personId: number, ids: number[], handSetIds: number[] = []): Observable<Applied> {
    return this.http.post<Applied>(`/api/transactions/${id}/similar/apply`, {
      person_id: personId,
      transaction_ids: ids,
      ...(handSetIds.length > 0 ? { hand_set_ids: handSetIds } : {}),
    });
  }

  // Takes a bulk apply back: each row goes to what it held, unless it was changed since. `restored` says how many.
  undoSimilar(applied: { category_key: string } | { person_id: number }, rows: Earlier[]): Observable<{ restored: number }> {
    return this.http.post<{ restored: number }>('/api/transactions/similar/undo', { ...applied, rows });
  }
}
