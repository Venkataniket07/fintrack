import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { Observable, catchError, forkJoin, map, of, tap } from 'rxjs';
import { LoadState } from './accounts.service';
import { refusalOr } from './api-error';
import {
  KeptApart,
  MarkedPayee,
  MarkedPayeeList,
  Merged,
  MergePreview,
  Offer,
  Party,
  PartyList,
  PayeeMarked,
  RecentChange,
  RecentChangeList,
  SameBusinessList,
  SimilarNameList,
  Unmerged,
} from './models/party';
import { LinkRow, LinkRowList, LinkSaved, LinkUndone, NameSuggestionPage, Person } from './models/person';
import { PeopleService } from './people.service';
import { Snackbar } from './shared/snackbar';
import { WaitingService } from './waiting.service';

// Every party (person, payee, institution) with its rows and raw totals, for the People page: rename and merge.
@Injectable({ providedIn: 'root' })
export class PartiesService {
  private readonly http = inject(HttpClient);
  private readonly people = inject(PeopleService);
  private readonly waiting = inject(WaitingService);
  private readonly bar = inject(Snackbar);

  readonly parties = signal<Party[]>([]);
  readonly state = signal<LoadState>('loading');
  // Payees of one known business that were made apart, and payees whose names fit, each offered for a merge. 'idle'
  // until the page asks.
  readonly offers = signal<Offer[]>([]);
  readonly offersState = signal<LoadState | 'idle'>('idle');
  // The links and merges that can still be undone, newest first. 'idle' until the page asks.
  readonly recent = signal<RecentChange[]>([]);
  readonly recentState = signal<LoadState | 'idle'>('idle');
  // When the user last pressed Find matches; null before the first time.
  readonly lastChecked = signal<string | null>(null);
  // The payees the user said are them, newest first.
  readonly mine = signal<MarkedPayee[]>([]);
  readonly mineState = signal<LoadState>('loading');

  // `quiet` keeps what is on screen while it loads, and keeps it if the read fails: the page swaps its whole body
  // for a skeleton while the state is 'loading'.
  load(quiet = false) {
    if (!quiet) this.state.set('loading');
    this.http.get<PartyList>('/api/parties').subscribe({
      next: (list) => {
        this.parties.set(list.items);
        this.state.set('ready');
      },
      error: () => {
        if (!quiet) this.state.set('error');
      },
    });
  }

  // `quiet` keeps what is on screen while it loads.
  loadMine(quiet = false) {
    if (!quiet) this.mineState.set('loading');
    this.http.get<MarkedPayeeList>('/api/people/mine').subscribe({
      next: (list) => {
        this.mine.set(list.items);
        this.mineState.set('ready');
      },
      error: () => {
        if (!quiet) this.mineState.set('error');
      },
    });
  }

  // Say a payee is the user. Its rows read "You" and it leaves the payee list until the answer's `save_id` is undone.
  markMine(payeeId: number): Observable<PayeeMarked> {
    return this.http.post<PayeeMarked>('/api/people/mine', { payee_id: payeeId }).pipe(
      tap(() => {
        this.loadMine(true);
        this.load(true);
      }),
    );
  }

  // The caller shows a refusal (see partyReason); the list and the small note change only on success.
  rename(id: number, name: string): Observable<Party> {
    return this.http.patch<Party>(`/api/parties/${id}`, { name }).pipe(
      tap((p) => {
        this.parties.update((list) => byName(list.map((x) => (x.id === p.id ? p : x))));
        this.bar.show(`Renamed to ${p.name}.`);
        this.refreshPeople();
      }),
    );
  }

  // The parties that match every word, in the name, a UPI ID or a row's narration. The list on screen is not changed.
  search(text: string): Observable<Party[]> {
    const q = text.trim().replace(/\s+/g, ' ');
    return this.http.get<PartyList>('/api/parties', { params: q ? { q } : {} }).pipe(map((l) => l.items));
  }

  // A name already there, in any case, is that person: the API answers 200 with the one it has.
  addPerson(name: string): Observable<{ party: Party; created: boolean }> {
    return this.http.post<Person>('/api/people', { name }, { observe: 'response' }).pipe(
      map((res) => {
        const p = res.body as Person;
        const party: Party = { id: p.id, kind: 'person', name: p.name, count: p.count, debit_paise: 0, credit_paise: 0, aliases: 0, linked: [] };
        return { party, created: res.status === 201 };
      }),
      tap(({ party, created }) => {
        if (created) this.parties.update((list) => byName([...list, party]));
        this.bar.show(created ? `Added ${party.name}.` : `${party.name} is already in your people.`);
        this.refreshPeople();
      }),
    );
  }

  // The rows of the chosen payees, newest first, to tick. Nothing is changed.
  linkRows(payeeIds: number[]): Observable<LinkRow[]> {
    return this.http
      .get<LinkRowList>('/api/people/link-rows', { params: { payee: payeeIds.map(String) } })
      .pipe(map((l) => l.items));
  }

  // Give the ticked rows to a person. A 409 `unticked_rows` is the warning: nothing was written; send again with the
  // answer in `linkFuture`.
  // Rows nobody has been given that carry this person's name, newest first, a page at a time. Nothing is changed.
  nameSuggestions(personId: number, offset = 0): Observable<NameSuggestionPage> {
    return this.http.get<NameSuggestionPage>(`/api/people/${personId}/name-suggestions`, {
      params: { limit: 50, offset },
    });
  }

  saveLink(personId: number, txnIds: number[], linkFuture?: boolean): Observable<LinkSaved> {
    const body: Record<string, unknown> = { person_id: personId, txn_ids: txnIds };
    if (linkFuture !== undefined) body['link_future'] = linkFuture;
    return this.http.post<LinkSaved>('/api/people/links', body).pipe(tap(() => this.afterLinkChange()));
  }

  undoLink(saveId: number): Observable<LinkUndone> {
    return this.http.post<LinkUndone>(`/api/people/links/${saveId}/undo`, {}).pipe(tap(() => this.afterLinkChange()));
  }

  // The people's row counts and totals moved, and a row's person may have too.
  private afterLinkChange() {
    this.load(true);
    this.refreshPeople();
    this.refreshRecent();
  }

  loadOffers() {
    this.readOffers().subscribe();
  }

  loadRecent() {
    // A quiet refresh of a list on screen keeps showing it; only a list that is not there yet is loading.
    if (this.recentState() !== 'ready') this.recentState.set('loading');
    this.http.get<RecentChangeList>('/api/people/recent').subscribe({
      next: (list) => {
        this.recent.set(list.items);
        this.recentState.set('ready');
      },
      error: () => {
        this.recent.set([]);
        this.recentState.set('error');
      },
    });
  }

  private refreshRecent() {
    if (this.recentState() !== 'idle') this.loadRecent();
  }

  loadChecked() {
    this.http.get<{ last_checked: string | null }>('/api/parties/offers/checked').subscribe({
      next: (r) => this.lastChecked.set(r.last_checked),
      error: () => undefined,
    });
  }

  // Note that matches were just asked for. The stamp is only a note, so a failure leaves the old one.
  markChecked() {
    this.http.post<{ last_checked: string | null }>('/api/parties/offers/checked', {}).subscribe({
      next: (r) => this.lastChecked.set(r.last_checked),
      error: () => undefined,
    });
  }

  // The number of offers now, or null when either list could not be read.
  readOffers(): Observable<number | null> {
    this.offersState.set('loading');
    // Both are read together, and a failure of either is a failure: a card that shows one kind and not the other would
    // count wrong. Each catches its own, so neither request is cancelled by the other.
    return forkJoin({
      business: this.http.get<SameBusinessList>('/api/parties/same-business').pipe(catchError(() => of(null))),
      names: this.http.get<SimilarNameList>('/api/parties/similar-names').pipe(catchError(() => of(null))),
    }).pipe(
      map(({ business, names }) => {
        if (business === null || names === null) {
          this.offers.set([]);
          this.offersState.set('error');
          return null;
        }
        const items = [...business.items, ...names.items];
        this.offers.set(items);
        this.offersState.set('ready');
        return items.length;
      }),
    );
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
        this.bar.show(`Merged ${source?.name ?? 'the party'} into ${target.name}.`);
        this.refreshPeople();
        this.refreshRecent();
        this.refreshOffers();
        this.waiting.load();
      }),
    );
  }

  // "These two are not one business": the pair is not offered again. A merge by hand is still possible.
  keepApart(id: number, other: number): Observable<KeptApart> {
    return this.http.post<KeptApart>(`/api/parties/${id}/keep-apart`, { other }).pipe(
      tap(() => {
        this.offers.update((list) => list.filter((o) => !this.isPair(o, id, other)));
        this.refreshOffers();
        this.waiting.load();
      }),
    );
  }

  // The pair may be offered again.
  undoKeepApart(id: number, other: number): Observable<KeptApart> {
    return this.http.delete<KeptApart>(`/api/parties/${id}/keep-apart/${other}`).pipe(
      tap(() => {
        this.refreshOffers();
        this.waiting.load();
      }),
    );
  }

  private isPair(o: Offer, a: number, b: number): boolean {
    return (o.source.id === a && o.target.id === b) || (o.source.id === b && o.target.id === a);
  }

  // The merged payee shows again with what is still where the merge put it.
  undoMerge(mergeId: number): Observable<Unmerged> {
    return this.http.post<Unmerged>(`/api/parties/merges/${mergeId}/undo`, {}).pipe(
      tap(() => {
        this.load(true);
        this.refreshOffers();
        this.refreshPeople();
        this.refreshRecent();
        this.waiting.load();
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
  return refusalOr(e, 'Could not save that. Try again.');
}
