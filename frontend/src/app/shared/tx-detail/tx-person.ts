import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  computed,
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

// Who the money went to or came from. It changes no total. The list is always shown: a person, None, or New
// person… to add one by name. Choosing saves at once, and the rows that look like this one are offered the same.
// The suggestion from the row's name is its own block under the fields (`TxPersonSuggestion`), which uses this one.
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

  protected readonly adding = signal(false);
  readonly saving = signal(false);
  protected readonly problem = signal('');
  protected readonly newName = signal('');

  // The people whose name the row carries, while the row has none. Asked once; a failure just shows none.
  readonly fits = signal<PersonFit[]>([]);

  // What was just picked, until the save answers; the list shows the row's own person again if it is refused.
  private readonly picked = signal<number | null | undefined>(undefined);
  protected readonly shown = computed(() => (this.picked() !== undefined ? this.picked() : this.row().person_id));
  // The people to choose from, with the row's own person when the list has not loaded or does not hold them.
  protected readonly options = computed(() => {
    const list = this.people.people().map((p) => ({ id: p.id, name: p.name }));
    const { person_id: id, person_name: name } = this.row();
    return id !== null && name !== null && !list.some((p) => p.id === id) ? [...list, { id, name }] : list;
  });

  private readonly nameBox = viewChild<ElementRef<HTMLInputElement>>('nameBox');

  constructor() {
    // The box for a new name takes the focus when it opens.
    effect(() => this.nameBox()?.nativeElement.focus());
    if (this.row().person_id === null) {
      this.people.fitsFor(this.row().id).subscribe({
        next: (list) => this.fits.set(list),
        error: () => this.fits.set([]),
      });
    }
  }

  // The suggestion's yes is the same save as choosing the person from the list, for this row only.
  accept(f: PersonFit) {
    this.save(f.person_id);
  }

  // "Someone else…" in the suggestion: the choice is the Person list above, so it takes the focus and opens.
  pickOther() {
    const list = this.host.nativeElement.querySelector('select');
    list?.focus();
    try {
      list?.showPicker();
    } catch {
      // Not every browser opens a list from a script; the focus is enough.
    }
  }

  protected retry() {
    this.session.retry();
  }

  protected cancelAdd(e: Event) {
    e.stopPropagation(); // Escape closes the box, not the dialog
    this.adding.set(false);
    this.newName.set('');
    this.problem.set('');
    this.session.refocus(this.host.nativeElement, 'person-select');
  }

  protected choose(e: Event) {
    const list = e.target as HTMLSelectElement;
    if (list.value === 'new') {
      // New person… opens the name box; the list goes back to the row's own person until one is added.
      const own = this.row().person_id;
      list.value = own === null ? '' : String(own);
      this.problem.set('');
      this.adding.set(true);
      return;
    }
    const id = list.value === '' ? null : Number(list.value);
    this.picked.set(id);
    this.save(id);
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
        this.picked.set(p.id);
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
        this.picked.set(undefined);
        this.session.put(done);
        this.fits.set([]);
        this.session.saved.set('person');
        this.adding.set(false);
        this.offers.current.set(null);
        this.session.clearMessages();
        this.session.refocus(this.host.nativeElement, 'person-select');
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
        // A refusal for want of a session keeps the pick to send again; any other puts the list back.
        if (this.unsaved() !== 'person') this.picked.set(undefined);
      },
    });
  }
}
