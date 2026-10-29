import { Injectable } from '@angular/core';
import type { AuthStatus } from './auth.service';

// The server writes a request as activity at most once a minute, so its idle clock can start up to a minute
// before this tab's last request. Timing from the last request, less this, never runs late.
const SERVER_WRITES_EVERY_MS = 60_000;

// When this tab thinks the session ends, from what the server last said and the requests made since. It only
// counts: no timer here ever makes a request, and the server stays the one that ends a session.
@Injectable({ providedIn: 'root' })
export class SessionClock {
  private idleEnds: number | null = null;
  private sessionEnds: number | null = null;
  private idleLimit: number | null = null;

  learn(s: AuthStatus) {
    const { idle_seconds_left: idle, session_seconds_left: total, idle_limit_seconds: limit } = s;
    if (!s.logged_in || idle === undefined || total === undefined || limit === undefined) {
      this.clear();
      return;
    }
    const now = Date.now();
    this.idleEnds = now + idle * 1000;
    this.sessionEnds = now + total * 1000;
    this.idleLimit = limit * 1000;
  }

  // A successful request starts the idle time over; the absolute limit does not move.
  touch() {
    if (this.idleLimit === null) return;
    this.idleEnds = Date.now() + this.idleLimit - SERVER_WRITES_EVERY_MS;
  }

  clear() {
    this.idleEnds = this.sessionEnds = this.idleLimit = null;
  }

  // The idle limit the server last reported, in seconds; null without a session.
  idleLimitSeconds(): number | null {
    return this.idleLimit === null ? null : this.idleLimit / 1000;
  }

  idleSecondsLeft(): number | null {
    return this.left(this.idleEnds);
  }

  sessionSecondsLeft(): number | null {
    return this.left(this.sessionEnds);
  }

  private left(ends: number | null): number | null {
    return ends === null ? null : Math.max(0, Math.round((ends - Date.now()) / 1000));
  }
}
