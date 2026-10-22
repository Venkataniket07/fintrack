import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { Observable, tap } from 'rxjs';
import { Account, AccountValues } from './models/account';

export type LoadState = 'loading' | 'error' | 'ready';

// Why a decision on the user's own name was not saved; shown beside that account.
export interface ActionError {
  id: number;
  message: string;
}

@Injectable({ providedIn: 'root' })
export class AccountsService {
  private readonly http = inject(HttpClient);

  readonly accounts = signal<Account[]>([]);
  readonly state = signal<LoadState>('loading');
  // The account whose decision is in flight; its buttons stay disabled.
  readonly busyId = signal<number | null>(null);
  readonly actionError = signal<ActionError | null>(null);
  // Result of the last decision, for the polite live region.
  readonly notice = signal('');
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

  // The caller shows a failure (see apiReason); the list and the notice change only on success.
  create(values: AccountValues): Observable<Account> {
    return this.http.post<Account>('/api/accounts', values).pipe(
      tap((created) => {
        this.accounts.update((list) => [...list, created]);
        this.notice.set(`Added ${created.name}.`);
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
        this.notice.set(`Saved ${saved.name}.`);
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
    this.notice.set('');
    this.http.post<Account>(`/api/accounts/${id}/own-name/${action}`, null).subscribe({
      next: (updated) => {
        this.accounts.update((list) => list.map((a) => (a.id === id ? updated : a)));
        this.busyId.set(null);
        this.notice.set(message(updated));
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
  const detail = (e.error as { detail?: unknown } | null)?.detail;
  return typeof detail === 'string' ? detail : 'Could not save that. Try again.';
}
