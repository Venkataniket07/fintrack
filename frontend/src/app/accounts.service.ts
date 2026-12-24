import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { Observable, tap } from 'rxjs';
import { refusalOr } from './api-error';
import { LoadState } from './load-state';
import { Account, AccountValues } from './models/account';
import { AccountCoverage } from './models/history';
import { Snackbar } from './shared/snackbar';

// Why a decision on the user's own name was not saved; shown beside that account.
export interface ActionError {
  id: number;
  message: string;
}

@Injectable({ providedIn: 'root' })
export class AccountsService {
  private readonly http = inject(HttpClient);
  private readonly bar = inject(Snackbar);

  readonly accounts = signal<Account[]>([]);
  readonly state = signal<LoadState>('loading');
  // The account whose decision is in flight; its buttons stay disabled.
  readonly busyId = signal<number | null>(null);
  readonly actionError = signal<ActionError | null>(null);
  // Which dates each account's statements cover. Null until it has been read, and after a failed read.
  readonly coverage = signal<AccountCoverage[] | null>(null);
  readonly coverageFailed = signal(false);
  readonly pendingNames = computed(() =>
    this.accounts().filter((a) => a.holder_name_status === 'suggested'),
  );

  load() {
    this.state.set('loading');
    this.http.get<Account[]>('/api/accounts').subscribe({
      next: (accounts) => {
        this.accounts.set(accounts);
        this.state.set('ready');
      },
      error: () => this.state.set('error'),
    });
  }

  // Only the Accounts page asks; the other pages that load the accounts do not draw coverage.
  loadCoverage() {
    this.coverageFailed.set(false);
    this.http.get<AccountCoverage[]>('/api/imports/coverage').subscribe({
      next: (coverage) => this.coverage.set(coverage),
      error: () => {
        this.coverage.set(null);
        this.coverageFailed.set(true);
      },
    });
  }

  // The caller shows a failure (see apiReason); the list and the snackbar change only on success.
  create(values: AccountValues): Observable<Account> {
    return this.http.post<Account>('/api/accounts', values).pipe(
      tap((created) => {
        this.accounts.update((list) => [...list, created]);
        this.bar.show(`Added ${created.name}.`);
      }),
    );
  }

  // Kind and bank are fixed once an account exists, so only these three are sent.
  update(id: number, values: AccountValues): Observable<Account> {
    const body = {
      name: values.name,
      account_no_masked: values.account_no_masked,
      parent_account_id: values.parent_account_id,
    };
    return this.http.patch<Account>(`/api/accounts/${id}`, body).pipe(
      tap((saved) => {
        this.accounts.update((list) => list.map((a) => (a.id === id ? saved : a)));
        this.bar.show(`Saved ${saved.name}.`);
      }),
    );
  }

  // Only these two calls save or decline the name; listing and editing never do.
  confirmOwnName(id: number) {
    this.decide(id, 'confirm', (a) => `Saved “${a.holder_name}” as your own name.`);
  }

  rejectOwnName(id: number) {
    this.decide(id, 'reject', (a) => `Not saved. “${a.holder_name}” will not be offered again.`);
  }

  private decide(id: number, action: 'confirm' | 'reject', message: (a: Account) => string) {
    if (this.busyId() !== null) return;
    this.busyId.set(id);
    this.actionError.set(null);
    this.http.post<Account>(`/api/accounts/${id}/own-name/${action}`, null).subscribe({
      next: (updated) => {
        this.accounts.update((list) => list.map((a) => (a.id === id ? updated : a)));
        this.busyId.set(null);
        this.bar.show(message(updated));
      },
      error: (e: HttpErrorResponse) => {
        this.busyId.set(null);
        this.actionError.set({ id, message: apiReason(e) });
      },
    });
  }
}

// The server's plain reason for a refusal, or a general one.
export function apiReason(e: HttpErrorResponse): string {
  return refusalOr(e, 'Could not save that. Try again.');
}
