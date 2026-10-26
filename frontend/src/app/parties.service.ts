import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { Observable, tap } from 'rxjs';
import { LoadState } from './accounts.service';
import { Party, PartyList } from './models/party';
import { PeopleService } from './people.service';

// Every party (person, payee, institution) with its rows and raw totals, for the People page: rename and merge.
@Injectable({ providedIn: 'root' })
export class PartiesService {
  private readonly http = inject(HttpClient);
  private readonly people = inject(PeopleService);

  readonly parties = signal<Party[]>([]);
  readonly state = signal<LoadState>('loading');
  readonly notice = signal('');

  load() {
    this.state.set('loading');
    this.http.get<PartyList>('/api/parties').subscribe({
      next: (list) => {
        this.parties.set(list.items);
        this.state.set('ready');
      },
      error: () => this.state.set('error'),
    });
  }

  // The caller shows a refusal (see partyReason); the list and the notice change only on success.
  rename(id: number, name: string): Observable<Party> {
    return this.http.patch<Party>(`/api/parties/${id}`, { name }).pipe(
      tap((p) => {
        this.parties.update((list) => byName(list.map((x) => (x.id === p.id ? p : x))));
        this.notice.set(`Renamed to ${p.name}.`);
        this.refreshPeople();
      }),
    );
  }

  // The source's aliases and rows move to the target and the source is removed; the answer is the target.
  merge(id: number, into: number): Observable<Party> {
    const source = this.parties().find((x) => x.id === id);
    return this.http.post<Party>(`/api/parties/${id}/merge`, { into }).pipe(
      tap((target) => {
        this.parties.update((list) => list.filter((x) => x.id !== id).map((x) => (x.id === target.id ? target : x)));
        this.notice.set(`Merged ${source?.name ?? 'the party'} into ${target.name}.`);
        this.refreshPeople();
      }),
    );
  }

  // The person list a row picks from may now hold a renamed or removed person.
  private refreshPeople() {
    if (this.people.state() === 'ready') this.people.load();
  }
}

function byName(list: Party[]): Party[] {
  return [...list].sort((a, b) => a.name.toLowerCase().localeCompare(b.name.toLowerCase()) || a.id - b.id);
}

// The server's plain reason for a refusal, or a general one.
export function partyReason(e: HttpErrorResponse): string {
  const detail = (e.error as { detail?: { message?: unknown } } | null)?.detail;
  return typeof detail?.message === 'string' ? detail.message : 'Could not save that. Try again.';
}
