import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, map } from 'rxjs';
import { PasswordInfo, RecoveryState, SessionLimits } from './models/settings';

@Injectable({ providedIn: 'root' })
export class SettingsService {
  private readonly http = inject(HttpClient);

  passwordInfo(): Observable<PasswordInfo> {
    return this.http.get<PasswordInfo>('/api/settings/password');
  }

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

  recovery(): Observable<RecoveryState> {
    return this.http.get<RecoveryState>('/api/settings/recovery');
  }

  // The only time the code exists in the clear: the caller shows it and keeps no copy.
  turnOnRecovery(password: string): Observable<string> {
    return this.http.post<{ code: string }>('/api/settings/recovery', { password }).pipe(map((r) => r.code));
  }

  turnOffRecovery(): Observable<void> {
    return this.http.delete<void>('/api/settings/recovery');
  }
}
