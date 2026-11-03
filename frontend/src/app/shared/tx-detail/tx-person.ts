import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  effect,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { PersonFit } from '../../models/person';
import { PeopleService } from '../../people.service';
import { formatIsoDate } from '../date';
import { SimilarPanel } from '../similar-panel/similar-panel';
import { TxDetailOffers } from './tx-detail-offers';
import { TxDetailSession } from './tx-detail-session';

// Who the money went to or came from. It changes no total. A person is chosen from the list or added by name,
// and the rows that look like this one are offered the same.
@Component({
  selector: 'app-tx-person',
  imports: [SimilarPanel],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './tx-person.scss',
  templateUrl: './tx-person.html',
})
export class TxPerson {
  private readonly session = inject(TxDetailSession);
  protected readonly offers = inject(TxDetailOffers);
  protected readonly people = inject(PeopleService);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);

  protected readonly row = this.session.row;
  protected readonly date = this.session.date;
  protected readonly unsaved = this.session.unsaved;
  protected readonly saved = this.session.saved;

  protected readonly editing = signal(false);
  protected readonly saving = signal(false);
  protected readonly problem = signal('');
  protected readonly newName = signal('');

  // The people whose name the row carries, while the row has none. Asked once; a failure just shows none.
  protected readonly fits = signal<PersonFit[]>([]);

  private readonly editor = viewChild<ElementRef<HTMLSelectElement>>('personEditor');

  constructor() {
    effect(() => this.editor()?.nativeElement.focus());
    if (this.row().person_id === null) {
      this.people.fitsFor(this.row().id).subscribe({
        next: (list) => this.fits.set(list),
        error: () => this.fits.set([]),
      });
    }
  }

  protected why(f: PersonFit): string {
    return f.matched === 'name' ? 'Same name as the person' : 'Same name as a row already given to them';
  }

  // The suggestion's yes is the same save as choosing the person from the list, for this row only.
  protected accept(f: PersonFit) {
    this.save(f.person_id);
  }

  protected retry() {
    this.session.retry();
  }

  protected toggle() {
    this.problem.set('');
    this.editing.update((v) => !v);
  }

  protected cancel(e: Event) {
    e.stopPropagation();
    this.editing.set(false);
    this.problem.set('');
    this.session.refocus(this.host.nativeElement, 'change-person');
  }

  protected choose(e: Event) {
    const value = (e.target as HTMLSelectElement).value;
    if (value) this.save(Number(value));
  }

  protected clear() {
    this.save(null);
  }

  protected typeName(e: Event) {
    this.newName.set((e.target as HTMLInputElement).value);
  }

  // A name already there, in any case, is that person: the API returns the existing one.
  protected add() {
    const name = this.newName().trim();
    if (!name || this.saving()) return;
    this.saving.set(true);
    this.problem.set('');
    this.session.unsaved.set(null);
    this.people.add(name).subscribe({
      next: (p) => {
        this.saving.set(false);
        this.newName.set('');
        this.save(p.id);
      },
      error: (err: HttpErrorResponse) => {
        this.saving.set(false);
        this.session.failed('person', err, this.problem, () => this.add());
      },
    });
  }

  private save(id: number | null) {
    if (this.saving()) return;
    const { svc, row, unsaved, saved } = this.session;
    this.saving.set(true);
    this.problem.set('');
    unsaved.set(null);
    saved.set(null);
    svc.setPerson(row().id, id).subscribe({
      next: (done) => {
        this.saving.set(false);
        this.session.put(done);
        this.fits.set([]);
        this.session.saved.set('person');
        this.editing.set(false);
        this.offers.current.set(null);
        this.session.clearMessages();
        this.session.refocus(this.host.nativeElement, 'change-person');
        if (id === null || done.person_name === null) {
          this.session.notice.set(
            `Cleared the person on the row of ${formatIsoDate(done.txn_date)}.`,
          );
          return;
        }
        this.session.notice.set(
          `Set ${done.person_name} on the row of ${formatIsoDate(done.txn_date)}.`,
        );
        this.offers.lookUp({ kind: 'person', id, label: done.person_name });
      },
      error: (err: HttpErrorResponse) => {
        this.saving.set(false);
        this.session.failed('person', err, this.problem, () => this.save(id));
      },
    });
  }
}
