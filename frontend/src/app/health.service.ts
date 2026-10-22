import { HttpClient } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';

export type ApiStatus = 'checking' | 'ok' | 'down';

@Injectable({ providedIn: 'root' })
export class HealthService {
  private readonly http = inject(HttpClient);
  readonly status = signal<ApiStatus>('checking');

  check() {
    this.http.get<{ status: string }>('/api/health').subscribe({
      next: (r) => this.status.set(r.status === 'ok' ? 'ok' : 'down'),
      error: () => this.status.set('down'),
    });
  }
}
