import { HttpClient } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';

export type ApiStatus = 'checking' | 'ok' | 'down';

@Injectable({ providedIn: 'root' })
export class HealthService {
  private readonly http = inject(HttpClient);
  readonly status = signal<ApiStatus>('checking');
  // The app's version, once the API has said it; empty before.
  readonly version = signal('');

  check() {
    this.http.get<{ status: string; version?: string }>('/api/health').subscribe({
      next: (r) => {
        this.status.set(r.status === 'ok' ? 'ok' : 'down');
        this.version.set(r.version ?? '');
      },
      error: () => this.status.set('down'),
    });
  }
}
