import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { Observable, tap } from 'rxjs';
import { refusalMessage } from './api-error';
import { SessionClock } from './session-clock';
import { SessionSync } from './session-sync';

// Mirrors GET /api/auth/status. The times are there only for a live session.
export interface AuthStatus {
  password_set: boolean;
  logged_in: boolean;
  idle_seconds_left?: number;
  session_seconds_left?: number;
  idle_limit_seconds?: number;
}

// Another tab hears of a request at most this often; the server writes activity only once a minute anyway.
const ANNOUNCE_EVERY_MS = 30_000;

@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly http = inject(HttpClient);
  private readonly sync = inject(SessionSync);
  private readonly clock = inject(SessionClock);
  private announcedAt = 0;

  // Null until the first answer; the shell shows no navigation until then.
  readonly status = signal<AuthStatus | null>(null);
  readonly loggedIn = computed(() => this.status()?.logged_in === true);

  refresh(): Observable<AuthStatus> {
    return this.http.get<AuthStatus>('/api/auth/status').pipe(tap((s) => this.learn(s)));
  }

  // The code is the one the app printed in the window it was started in; without it a first visitor could claim the app.
  setup(password: string, code: string): Observable<AuthStatus> {
    return this.http
      .post<AuthStatus>('/api/auth/setup', { password, code })
      .pipe(tap((s) => this.started(s)));
  }

  login(password: string): Observable<AuthStatus> {
    return this.http
      .post<AuthStatus>('/api/auth/login', { password })
      .pipe(tap((s) => this.started(s)));
  }

  // Other sessions end on the server; this one stays, so the status and the other tabs are left as they are.
  changePassword(current: string, newPassword: string): Observable<void> {
    return this.http.post<void>('/api/auth/password', { current, new: newPassword });
  }

  // For someone who cannot log in, so it starts no session: they log in with the new password.
  useRecoveryCode(code: string, newPassword: string): Observable<void> {
    return this.http.post<void>('/api/auth/recovery/use', { code, new: newPassword });
  }

  logout(): Observable<void> {
    return this.http.post<void>('/api/auth/logout', null).pipe(
      tap(() => {
        this.learn({ password_set: true, logged_in: false });
        this.sync.announce('logout');
      }),
    );
  }

  // Everything was erased: no password, no session. The next screen is the first-run setup.
  erased() {
    this.learn({ password_set: false, logged_in: false });
    this.sync.announce('logout');
  }

  // The server ended the session (idle or absolute limit): the next screen is the login.
  expire() {
    this.status.update((s) => (s ? { ...s, logged_in: false } : s));
    this.clock.clear();
  }

  // The server refused a request for want of a session, but the page stays up while the person logs in again, so
  // the shell keeps its layout. Only the time count stops: there is nothing left to warn about.
  lapsed() {
    this.clock.clear();
  }

  // The status says the session ended, but the page stays up under the login box, so the shell keeps its layout
  // as in lapsed(); a status that was just read as logged out is put back to what the page is still showing.
  holdForLogin() {
    this.status.update((s) => (s ? { ...s, logged_in: true } : s));
    this.clock.clear();
  }

  // A data request succeeded, which the server counts as activity; the other tabs share the session.
  active() {
    if (!this.loggedIn()) return;
    this.clock.touch();
    const now = Date.now();
    if (now - this.announcedAt < ANNOUNCE_EVERY_MS) return;
    this.announcedAt = now;
    this.sync.announce('active');
  }

  // Another tab's request. It is not passed on, or two tabs would hand it back and forth.
  heardActive() {
    if (this.loggedIn()) this.clock.touch();
  }

  private started(s: AuthStatus) {
    this.learn(s);
    this.sync.announce('login');
  }

  private learn(s: AuthStatus) {
    this.status.set(s);
    this.clock.learn(s);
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
  const wait = Number(e.headers?.get('Retry-After'));
  const message =
    e.status === 0 ? 'Could not reach the local API. Check that it is running.' : (refusalMessage(e) ?? fallback);
  return { message, wait: Number.isFinite(wait) && wait > 0 ? wait : 0 };
}
