import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import { SessionLimits } from './models/settings';

@Injectable({ providedIn: 'root' })
export class SettingsService {
  private readonly http = inject(HttpClient);

  sessionLimits(): Observable<SessionLimits> {
    return this.http.get<SessionLimits>('/api/settings/session');
  }

  // Applies to the logins that are already open as well as to new ones.
  saveSessionLimits(idleSeconds: number, maxSeconds: number): Observable<SessionLimits> {
    return this.http.put<SessionLimits>('/api/settings/session', {
      idle_seconds: idleSeconds,
      max_seconds: maxSeconds,
    });
  }
}
