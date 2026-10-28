import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { Observable, tap } from 'rxjs';
import { SessionSync } from './session-sync';

// Mirrors GET /api/auth/status.
export interface AuthStatus {
  password_set: boolean;
  logged_in: boolean;
}

@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly http = inject(HttpClient);
  private readonly sync = inject(SessionSync);

  // Null until the first answer; the shell shows no navigation until then.
  readonly status = signal<AuthStatus | null>(null);
  readonly loggedIn = computed(() => this.status()?.logged_in === true);

  refresh(): Observable<AuthStatus> {
    return this.http.get<AuthStatus>('/api/auth/status').pipe(tap((s) => this.status.set(s)));
  }

  setup(password: string): Observable<AuthStatus> {
    return this.http
      .post<AuthStatus>('/api/auth/setup', { password })
      .pipe(tap((s) => this.started(s)));
  }

  login(password: string): Observable<AuthStatus> {
    return this.http
      .post<AuthStatus>('/api/auth/login', { password })
      .pipe(tap((s) => this.started(s)));
  }

  logout(): Observable<void> {
    return this.http.post<void>('/api/auth/logout', null).pipe(
      tap(() => {
        this.status.set({ password_set: true, logged_in: false });
        this.sync.announce('logout');
      }),
    );
  }

  // The server ended the session (idle or 12 h limit): the next screen is the login.
  expire() {
    this.status.update((s) => (s ? { ...s, logged_in: false } : s));
  }

  private started(s: AuthStatus) {
    this.status.set(s);
    this.sync.announce('login');
  }
}

// `next` comes from the address bar, so only a path inside this app is followed.
export function safeNext(next: string | null): string {
  return next && next.startsWith('/') && !next.startsWith('//') && !next.includes('\\') ? next : '/';
}

export interface AuthFailure {
  message: string;
  // Seconds until another try is allowed (Retry-After), 0 when none.
  wait: number;
}

// The API's own wording is plain, so it is shown as is.
export function authFailure(e: unknown, fallback: string): AuthFailure {
  if (!(e instanceof HttpErrorResponse)) return { message: fallback, wait: 0 };
  const detail = (e.error as { detail?: unknown } | null)?.detail;
  const wait = Number(e.headers?.get('Retry-After'));
  const message =
    e.status === 0
      ? 'Could not reach the local API. Check that it is running.'
      : typeof detail === 'string'
        ? detail
        : fallback;
  return { message, wait: Number.isFinite(wait) && wait > 0 ? wait : 0 };
}
