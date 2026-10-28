import { DestroyRef, Injectable, InjectionToken, inject } from '@angular/core';

export type SessionEvent = 'login' | 'logout' | 'active';

// The part of BroadcastChannel this app uses, so a test can stand in for the browser.
export interface SessionChannel {
  postMessage(message: unknown): void;
  onmessage: ((e: MessageEvent) => void) | null;
  close(): void;
}

export const SESSION_CHANNEL = new InjectionToken<SessionChannel | null>('session channel', {
  providedIn: 'root',
  factory: () => {
    try {
      return typeof BroadcastChannel === 'undefined'
        ? null
        : new BroadcastChannel('fintrack-session');
    } catch {
      return null;
    }
  },
});

// Tells the other tabs of this browser that the shared session was started, ended or used. The message is only
// the word: no token or password ever goes on the channel, and a tab asks the API before it believes a login.
@Injectable({ providedIn: 'root' })
export class SessionSync {
  private readonly channel = inject(SESSION_CHANNEL);

  constructor() {
    inject(DestroyRef).onDestroy(() => this.channel?.close());
  }

  announce(event: SessionEvent) {
    this.channel?.postMessage(event);
  }

  // One listener: the shell's. A browser sends a message to the other tabs, never to the one that sent it.
  listen(handler: (event: SessionEvent) => void) {
    if (!this.channel) return;
    this.channel.onmessage = (e) => {
      if (e.data === 'login' || e.data === 'logout' || e.data === 'active') handler(e.data);
    };
  }
}
