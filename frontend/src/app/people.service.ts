import { HttpClient } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { Observable, tap } from 'rxjs';
import { LoadState } from './accounts.service';
import { PeopleList, Person } from './models/person';

// The persons a row can be given. A person is a field on the row, not a category: totals stay by category.
@Injectable({ providedIn: 'root' })
export class PeopleService {
  private readonly http = inject(HttpClient);

  readonly people = signal<Person[]>([]);
  readonly state = signal<LoadState>('loading');

  load() {
    this.state.set('loading');
    this.http.get<PeopleList>('/api/people').subscribe({
      next: (list) => {
        this.people.set(list.items);
        this.state.set('ready');
      },
      error: () => this.state.set('error'),
    });
  }

  // A name already there, in any case, comes back as that person, so the list never holds it twice.
  add(name: string): Observable<Person> {
    return this.http.post<Person>('/api/people', { name }).pipe(
      tap((p) => {
        if (this.people().some((x) => x.id === p.id)) return;
        this.people.update((list) => [...list, p].sort((a, b) => a.name.localeCompare(b.name)));
      }),
    );
  }
}
