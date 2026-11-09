import { DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';
import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  Injector,
  afterNextRender,
  computed,
  inject,
  signal,
} from '@angular/core';
import { Subscription } from 'rxjs';
import { Party } from '../../models/party';
import { LinkRow } from '../../models/person';
import { PartiesService, partyReason } from '../../parties.service';
import { IsoDatePipe } from '../../shared/date';
import { DialogFrame } from '../../shared/dialog-frame';
import { Dropdown } from '../../shared/dropdown';
import { Money } from '../../shared/money';
import { Snackbar } from '../../shared/snackbar';

const PAUSE_MS = 250;
const SHOWN = 20;
// A payee can have thousands of rows; the list shows this many at a time and the ticks cover all of them.
const ROWS_SHOWN = 100;
const NEW_PERSON = 'new';

interface Made {
  id: number;
  name: string;
  created: boolean;
}

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
const isPayee = (p: Party) => p.kind === 'merchant' || p.kind === 'institution';

export interface AddPersonData {
  person?: Party; // link payees to this existing person instead of adding one
  payee?: Party; // link the rows of this one payee: the person is chosen in the popup
}

// Three steps in one popup. The first adds the person by name; if the box under it is ticked the second follows, where
// the payees that are theirs are chosen, and the third lists their rows to tick: only ticked rows are given to the
// person, and rows whose person the user chose by hand cannot be ticked. One Undo takes the link back; the person stays.
// Opened for a person who is already there it starts at the second step; opened for a payee it starts at the third,
// with a list of people to choose from.
@Component({
  selector: 'app-add-person',
  imports: [DialogFrame, Dropdown, IsoDatePipe, Money],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './add-person.scss',
  templateUrl: './add-person.html',
})
export class AddPerson {
  private readonly svc = inject(PartiesService);
  private readonly bar = inject(Snackbar);
  protected readonly ref = inject<DialogRef<boolean>>(DialogRef);
  private readonly data = inject<AddPersonData | null>(DIALOG_DATA, { optional: true });
  protected readonly existing = this.data?.person ?? null;
  protected readonly payee = this.data?.payee ?? null;
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly injector = inject(Injector);

  protected readonly name = signal('');
  protected readonly pick = signal(true);
  protected readonly search = signal('');
  // What the API found for the words typed; null while the box is empty and the whole payee list shows.
  private readonly found = signal<Party[] | null>(null);
  protected readonly chosen = signal<Party[]>(this.payee ? [this.payee] : []);
  // The rows of the chosen payees, once asked for; null while the payees are being chosen.
  protected readonly rows = signal<LinkRow[] | null>(null);
  protected readonly loadingRows = signal(false);
  protected readonly ticked = signal<ReadonlySet<number>>(new Set());
  protected readonly rowLimit = signal(ROWS_SHOWN);
  // Opened for a payee: who gets the rows, one of the people or a new one.
  protected readonly people = computed(() =>
    this.svc
      .parties()
      .filter((p) => p.kind === 'person')
      .sort((a, b) => a.name.toLowerCase().localeCompare(b.name.toLowerCase())),
  );
  protected readonly choice = signal<string>(
    String(this.payee?.linked[0]?.person_id ?? this.people()[0]?.id ?? NEW_PERSON),
  );
  protected readonly newName = signal('');
  protected readonly busy = signal(false);
  protected readonly error = signal('');
  // How many rows the save left because they use a UPI ID of the rows linked; the user answers before it goes on.
  protected readonly ask = signal<number | null>(null);

  // The person, once there is one; a retry links, it does not add again.
  private readonly made = signal<Made | null>(
    this.existing && { id: this.existing.id, name: this.existing.name, created: false },
  );
  protected readonly step = computed<'name' | 'payees' | 'rows'>(() => {
    if (this.payee || this.rows() !== null) return 'rows';
    return this.made() ? 'payees' : 'name';
  });
  protected readonly title = computed(() => {
    if (this.payee) return `Link “${this.payee.name}” to a person`;
    const made = this.made();
    return made ? `Link payees to ${made.name}` : 'Add person';
  });
  protected readonly selectable = computed(() => (this.rows() ?? []).filter((r) => !r.hand_set));
  protected readonly shownRows = computed(() => (this.rows() ?? []).slice(0, this.rowLimit()));
  protected readonly moreRows = computed(() => (this.rows()?.length ?? 0) - this.shownRows().length);
  protected readonly handSet = computed(() => (this.rows() ?? []).filter((r) => r.hand_set).length);
  private rowIds: number[] | null = null;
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
    if (this.payee) this.loadRows();
  }

  protected typeName(e: Event) {
    this.name.set((e.target as HTMLInputElement).value);
  }

  protected togglePick(e: Event) {
    this.pick.set((e.target as HTMLInputElement).checked);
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
    this.chosen.update((list) =>
      list.some((c) => c.id === p.id) ? list.filter((c) => c.id !== p.id) : [...list, p],
    );
    this.reset();
  }

  // Another set of payees means another set of rows.
  private reset() {
    this.rowIds = null;
    this.ask.set(null);
  }

  protected canSubmit(): boolean {
    if (this.busy() || this.loadingRows()) return false;
    switch (this.step()) {
      case 'name':
        return this.name().trim().length > 0;
      case 'payees':
        return this.chosen().length > 0;
      default:
        return (
          this.rows() !== null &&
          this.ticked().size > 0 &&
          (this.choice() !== NEW_PERSON || !this.payee || this.newName().trim().length > 0)
        );
    }
  }

  protected submit(e: Event) {
    e.preventDefault();
    if (!this.canSubmit()) return;
    this.error.set('');
    if (this.step() === 'payees') {
      this.loadRows();
      return;
    }
    this.busy.set(true);
    if (this.step() === 'rows') {
      this.link();
      return;
    }
    this.svc.addPerson(this.name().trim()).subscribe({
      next: ({ party, created }) => {
        this.busy.set(false);
        if (!this.pick()) {
          this.ref.close(true);
          return;
        }
        this.made.set({ id: party.id, name: party.name, created });
        // The name box is gone, so focus would be lost to the page.
        afterNextRender(
          () => this.host.nativeElement.querySelector<HTMLElement>('#payee-search')?.focus(),
          {
            injector: this.injector,
          },
        );
      },
      error: (err: HttpErrorResponse) => {
        this.busy.set(false);
        this.error.set(partyReason(err));
      },
    });
  }

  // Every row of the chosen payees is listed; the ones the user chose a person for by hand cannot be ticked.
  private loadRows() {
    this.loadingRows.set(true);
    const ids = this.chosen()
      .map((p) => p.id)
      .sort((a, b) => a - b);
    this.svc.linkRows(ids).subscribe({
      next: (rows) => {
        this.loadingRows.set(false);
        this.rowLimit.set(ROWS_SHOWN);
        this.ticked.set(new Set(rows.filter((r) => !r.hand_set).map((r) => r.id)));
        this.rows.set(rows);
        afterNextRender(
          () => this.host.nativeElement.querySelector<HTMLElement>('.row-ticks input')?.focus(),
          { injector: this.injector },
        );
      },
      error: (err: HttpErrorResponse) => {
        this.loadingRows.set(false);
        this.failed(err);
      },
    });
  }

  protected back() {
    this.rows.set(null);
    this.reset();
    this.error.set('');
  }

  protected isTicked(r: LinkRow): boolean {
    return this.ticked().has(r.id);
  }

  protected tickRow(r: LinkRow) {
    this.ticked.update((set) => {
      const next = new Set(set);
      if (!next.delete(r.id)) next.add(r.id);
      return next;
    });
    this.ask.set(null);
  }

  protected tickAll(on: boolean) {
    this.ticked.set(on ? new Set(this.selectable().map((r) => r.id)) : new Set());
    this.ask.set(null);
  }

  protected showMoreRows() {
    this.rowLimit.update((n) => n + ROWS_SHOWN);
  }

  protected pickPerson(e: Event) {
    this.choice.set((e.target as HTMLSelectElement).value);
  }

  protected typeNewName(e: Event) {
    this.newName.set((e.target as HTMLInputElement).value);
  }

  // Why a row cannot be ticked, or who it is given to now; empty for an ordinary row.
  protected rowNote(r: LinkRow): string {
    if (r.hand_set) {
      return r.person_name ? `Set to ${r.person_name} by you · skipped` : 'Set to nobody by you · skipped';
    }
    return r.person_name ? `Now ${r.person_name}` : '';
  }

  private link() {
    this.rowIds = [...this.ticked()].sort((a, b) => a - b);
    if (this.made() || !this.payee) {
      this.save();
      return;
    }
    if (this.choice() !== NEW_PERSON) {
      const chosen = this.people().find((p) => String(p.id) === this.choice());
      if (!chosen) {
        this.busy.set(false);
        return;
      }
      this.made.set({ id: chosen.id, name: chosen.name, created: false });
      this.save();
      return;
    }
    this.svc.addPerson(this.newName().trim()).subscribe({
      next: ({ party, created }) => {
        this.made.set({ id: party.id, name: party.name, created });
        this.save();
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

  private save(linkFuture?: boolean) {
    const made = this.made();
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
    const made = this.made();
    const lead = made?.created
      ? `${made.name} was added, but their payees could not be linked.`
      : 'The payees could not be linked.';
    this.error.set(`${lead} ${partyReason(err)}`);
  }

  // `saveId` is null when no row needed changing.
  private finish(saveId: number | null) {
    const made = this.made() as Made;
    const left = this.handSet()
      ? ` ${this.handSet()} ${this.handSet() === 1 ? 'row you set by hand was' : 'rows you set by hand were'} left alone.`
      : '';
    const linked = plural(this.rowIds?.length ?? 0, 'row', 'rows');
    const from = this.payee ? `“${this.payee.name}”` : plural(this.chosen().length, 'payee', 'payees');
    this.ref.close(true);
    const text = made.created
      ? `Added ${made.name} and linked ${linked} from ${from}.${left}`
      : `Linked ${linked} from ${from} to ${made.name}.${left}`;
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
