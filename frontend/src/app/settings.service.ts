import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, map } from 'rxjs';
import { PasswordInfo, RecoveryState, SessionLimits } from './models/settings';

export interface StorageUsage {
  used_bytes: number;
  limit_bytes: number;
  files: number;
}

@Injectable({ providedIn: 'root' })
export class SettingsService {
  private readonly http = inject(HttpClient);

  storageUsage(): Observable<StorageUsage> {
    return this.http.get<StorageUsage>('/api/settings/storage');
  }

  deleteStatements(): Observable<{ files_removed: number; failed_files: number }> {
    return this.http.delete<{ files_removed: number; failed_files: number }>(
      '/api/settings/storage?confirm=true',
    );
  }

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

  // The passphrase goes in the body, never a URL. The file is sealed by the server and named by it.
  sealedBackup(passphrase: string): Observable<{ blob: Blob; name: string }> {
    return this.http.post('/api/backup/zip/sealed', { passphrase }, { observe: 'response', responseType: 'blob' }).pipe(
      map((r) => ({
        blob: r.body as Blob,
        name: /filename="?([^";]+)"?/.exec(r.headers.get('Content-Disposition') ?? '')?.[1] ?? 'fintrack-backup.ftbackup',
      })),
    );
  }

  // Needs the password again. Every row, stored statement and migration copy goes; the session ends.
  eraseAll(password: string): Observable<void> {
    return this.http.post<void>('/api/data/erase', { password, confirm: 'erase' });
  }

  turnOffRecovery(): Observable<void> {
    return this.http.delete<void>('/api/settings/recovery');
  }
}
