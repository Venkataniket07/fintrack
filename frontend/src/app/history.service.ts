import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { Observable, forkJoin, tap } from 'rxjs';
import { LoadState } from './accounts.service';
import {
  AccountCoverage,
  FileDeleted,
  HistoryItem,
  UndoPreview,
  UndoResult,
} from './models/history';
import { WaitingService } from './waiting.service';

@Injectable({ providedIn: 'root' })
export class HistoryService {
  private readonly http = inject(HttpClient);
  private readonly waiting = inject(WaitingService);

  readonly items = signal<HistoryItem[]>([]);
  readonly coverage = signal<AccountCoverage[]>([]);
  readonly state = signal<LoadState>('loading');

  // Both lists, newest import first. `quiet` keeps what is on screen while the new lists load.
  load(quiet = false) {
    if (!quiet) this.state.set('loading');
    forkJoin({
      items: this.http.get<HistoryItem[]>('/api/imports'),
      coverage: this.http.get<AccountCoverage[]>('/api/imports/coverage'),
    }).subscribe({
      next: ({ items, coverage }) => {
        this.items.set(items);
        this.coverage.set(coverage);
        this.state.set('ready');
      },
      error: () => {
        if (!quiet) this.state.set('error');
      },
    });
  }

  // A plain link: the browser sends the session cookie and saves the file under its own name.
  fileUrl(id: number): string {
    return `/api/imports/${id}/file`;
  }

  // The stored file goes, for this import and every import of the same file. Rows stay.
  deleteFile(id: number): Observable<FileDeleted> {
    return this.http.delete<FileDeleted>(`/api/imports/${id}/file`, {
      params: new HttpParams().set('confirm', 'true'),
    });
  }

  // What an undo would drop of the user's own choices. Changes nothing.
  undoPreview(id: number): Observable<UndoPreview> {
    return this.http.get<UndoPreview>(`/api/imports/${id}/undo-preview`);
  }

  // Refused with code `confirmed_links` while confirmed transfers use rows of this import, unless `unlink`,
  // and with `hand_edits` while rows carry the user's own choices, unless `confirmEdits`.
  undo(id: number, unlink: boolean, confirmEdits = false): Observable<UndoResult> {
    let params = new HttpParams();
    if (unlink) params = params.set('unlink_transfers', 'true');
    if (confirmEdits) params = params.set('confirm_edits', 'true');
    return this.http
      .post<UndoResult>(`/api/imports/${id}/undo`, null, { params })
      .pipe(tap(() => this.waiting.load())); // the undo runs the matcher and the series again
  }
}
