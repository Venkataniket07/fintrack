import { DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';
import { HttpErrorResponse } from '@angular/common/http';
import { ChangeDetectionStrategy, Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { Subscription } from 'rxjs';
import { Party } from '../../models/party';
import { PartiesService, partyReason } from '../../parties.service';
import { DialogFrame } from '../../shared/dialog-frame';
import { Snackbar } from '../../shared/snackbar';

const PAUSE_MS = 250;
const SHOWN = 20;

interface Made {
  id: number;
  name: string;
  created: boolean;
}

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
const isPayee = (p: Party) => p.kind === 'merchant' || p.kind === 'institution';

export interface AddPersonData {
  person: Party; // link payees to this existing person instead of adding one
}

// Add a person and, in the same popup, choose the payees that are theirs. On Create the person is added, then every
// row of the chosen payees is given to them, except rows whose person the user chose by hand. One Undo takes the link
// back; the person stays. Opened for a person who is already there, it only links.
@Component({
  selector: 'app-add-person',
  imports: [DialogFrame],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './add-person.scss',
  templateUrl: './add-person.html',
})
export class AddPerson {
  private readonly svc = inject(PartiesService);
  private readonly bar = inject(Snackbar);
  protected readonly ref = inject<DialogRef<boolean>>(DialogRef);
  protected readonly existing = inject<AddPersonData | null>(DIALOG_DATA, { optional: true })?.person ?? null;
  protected readonly title = this.existing ? `Link payees to ${this.existing.name}` : 'Add person';
  protected readonly action = this.existing ? 'Link payees' : 'Create person';

  protected readonly name = signal('');
  protected readonly search = signal('');
  // What the API found for the words typed; null while the box is empty and the whole payee list shows.
  private readonly found = signal<Party[] | null>(null);
  protected readonly chosen = signal<Party[]>([]);
  protected readonly busy = signal(false);
  protected readonly error = signal('');
  // How many rows the save left because they use a UPI ID of the rows linked; the user answers before it goes on.
  protected readonly ask = signal<number | null>(null);

  private made: Made | null = this.existing && { id: this.existing.id, name: this.existing.name, created: false };
  protected readonly started = signal(this.existing !== null); // the person exists; a retry links, it does not add again
  private rowIds: number[] | null = null;
  private handSet = 0;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private lookup: Subscription | undefined;

  protected readonly candidates = computed(() => {
    const list = this.found() ?? this.svc.parties();
    return list.filter(isPayee);
  });
  protected readonly shown = computed(() => this.candidates().slice(0, SHOWN));
  protected readonly hidden = computed(() => Math.max(0, this.candidates().length - SHOWN));

  constructor() {
    inject(DestroyRef).onDestroy(() => {
      clearTimeout(this.timer);
      this.lookup?.unsubscribe();
    });
  }

  protected typeName(e: Event) {
    this.name.set((e.target as HTMLInputElement).value);
  }

  // The API is asked once typing stops, and an older answer never replaces a newer one.
  protected typeSearch(e: Event) {
    const text = (e.target as HTMLInputElement).value;
    this.search.set(text);
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.lookFor(text), PAUSE_MS);
  }

  private lookFor(text: string) {
    this.lookup?.unsubscribe();
    if (!text.trim()) {
      this.found.set(null);
      return;
    }
    this.lookup = this.svc.search(text).subscribe({
      next: (list) => this.found.set(list),
      error: () => this.found.set(null),
    });
  }

  protected isChosen(p: Party): boolean {
    return this.chosen().some((c) => c.id === p.id);
  }

  protected toggle(p: Party) {
    this.chosen.update((list) => (list.some((c) => c.id === p.id) ? list.filter((c) => c.id !== p.id) : [...list, p]));
    this.reset();
  }

  // Another set of payees means another set of rows.
  private reset() {
    this.rowIds = null;
    this.ask.set(null);
  }

  protected canCreate(): boolean {
    if (this.busy()) return false;
    if (this.existing) return this.chosen().length > 0;
    return this.started() || this.name().trim().length > 0;
  }

  protected submit(e: Event) {
    e.preventDefault();
    if (!this.canCreate()) return;
    this.busy.set(true);
    this.error.set('');
    if (this.made) {
      this.link();
      return;
    }
    this.svc.addPerson(this.name().trim()).subscribe({
      next: ({ party, created }) => {
        this.made = { id: party.id, name: party.name, created };
        this.started.set(true);
        if (this.chosen().length === 0) this.ref.close(true);
        else this.link();
      },
      error: (err: HttpErrorResponse) => {
        this.busy.set(false);
        this.error.set(partyReason(err));
      },
    });
  }

  protected answer(linkFuture: boolean) {
    this.ask.set(null);
    this.busy.set(true);
    this.save(linkFuture);
  }

  private link() {
    if (this.rowIds !== null) {
      this.save();
      return;
    }
    const ids = this.chosen().map((p) => p.id).sort((a, b) => a - b);
    this.svc.linkRows(ids).subscribe({
      next: (rows) => {
        const ticked = rows.filter((r) => !r.hand_set);
        this.handSet = rows.length - ticked.length;
        this.rowIds = ticked.map((r) => r.id);
        if (this.rowIds.length === 0) this.finish(null);
        else this.save();
      },
      error: (err: HttpErrorResponse) => this.failed(err),
    });
  }

  private save(linkFuture?: boolean) {
    const made = this.made;
    if (!made || !this.rowIds) return;
    this.svc.saveLink(made.id, this.rowIds, linkFuture).subscribe({
      next: (done) => this.finish(done.save_id),
      error: (err: HttpErrorResponse) => {
        const detail = (err.error as { detail?: { code?: string; count?: number } } | null)?.detail;
        if (err.status === 409 && detail?.code === 'unticked_rows') {
          this.busy.set(false);
          this.ask.set(detail.count ?? 0);
          return;
        }
        this.failed(err);
      },
    });
  }

  private failed(err: HttpErrorResponse) {
    this.busy.set(false);
    const lead = this.made?.created
      ? `${this.made.name} was added, but their payees could not be linked.`
      : 'The payees could not be linked.';
    this.error.set(`${lead} ${partyReason(err)}`);
  }

  // `saveId` is null when no row was left to link.
  private finish(saveId: number | null) {
    const made = this.made as Made;
    const payees = plural(this.chosen().length, 'payee', 'payees');
    const left = this.handSet
      ? ` ${this.handSet} ${this.handSet === 1 ? 'row you set by hand was' : 'rows you set by hand were'} left alone.`
      : '';
    this.ref.close(true);
    if (saveId === null && this.rowIds?.length === 0) {
      const lead = made.created ? `Added ${made.name}. ` : '';
      this.bar.show(`${lead}Every row of those payees was set by hand, so none was linked.`);
      return;
    }
    const linked = plural(this.rowIds?.length ?? 0, 'row', 'rows');
    const text = made.created
      ? `Added ${made.name} and linked ${linked} from ${payees}.${left}`
      : `Linked ${linked} from ${payees} to ${made.name}.${left}`;
    this.bar.show(
      text,
      saveId === null
        ? undefined
        : {
            run: () =>
              this.svc.undoLink(saveId).subscribe({
                next: () => this.bar.show('Link undone.'),
                error: (e: HttpErrorResponse) => this.bar.show(partyReason(e)),
              }),
          },
    );
  }
}
