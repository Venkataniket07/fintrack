import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { Observable, tap } from 'rxjs';
import { LoadState } from './accounts.service';
import { Merged, MergePreview, Party, PartyList, SameBusiness, SameBusinessList, Unmerged } from './models/party';
import { PeopleService } from './people.service';

// Every party (person, payee, institution) with its rows and raw totals, for the People page: rename and merge.
@Injectable({ providedIn: 'root' })
export class PartiesService {
  private readonly http = inject(HttpClient);
  private readonly people = inject(PeopleService);

  readonly parties = signal<Party[]>([]);
  readonly state = signal<LoadState>('loading');
  readonly notice = signal('');
  // Payees of one known business that were made apart, each offered for a merge. 'idle' until the page asks.
  readonly offers = signal<SameBusiness[]>([]);
  readonly offersState = signal<LoadState | 'idle'>('idle');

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

  loadOffers() {
    this.offersState.set('loading');
    this.http.get<SameBusinessList>('/api/parties/same-business').subscribe({
      next: (list) => {
        this.offers.set(list.items);
        this.offersState.set('ready');
      },
      error: () => {
        this.offers.set([]);
        this.offersState.set('error');
      },
    });
  }

  // What the merge would do to the recurring payments; nothing is changed.
  preview(id: number, into: number): Observable<MergePreview> {
    return this.http.get<MergePreview>(`/api/parties/${id}/merge-preview`, { params: { into } });
  }

  // The source's aliases and rows move to the target and the source is hidden; the answer is the target and the
  // number to undo it with. `acceptSharedSeries` is the yes to two equal recurring payments becoming one.
  merge(id: number, into: number, acceptSharedSeries = false): Observable<Merged> {
    const source = this.parties().find((x) => x.id === id);
    const body = acceptSharedSeries ? { into, accept_shared_series: true } : { into };
    return this.http.post<Merged>(`/api/parties/${id}/merge`, body).pipe(
      tap((target) => {
        this.parties.update((list) => list.filter((x) => x.id !== id).map((x) => (x.id === target.id ? target : x)));
        this.offers.update((list) => list.filter((o) => o.source.id !== id && o.target.id !== id));
        this.notice.set(`Merged ${source?.name ?? 'the party'} into ${target.name}.`);
        this.refreshPeople();
        this.refreshOffers();
      }),
    );
  }

  // The merged payee shows again with what is still where the merge put it.
  undoMerge(mergeId: number): Observable<Unmerged> {
    return this.http.post<Unmerged>(`/api/parties/merges/${mergeId}/undo`, {}).pipe(
      tap(() => {
        this.load();
        this.refreshOffers();
        this.refreshPeople();
      }),
    );
  }

  private refreshOffers() {
    if (this.offersState() !== 'idle') this.loadOffers();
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
