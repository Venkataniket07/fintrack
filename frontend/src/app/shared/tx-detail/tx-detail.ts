import { DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';
import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  Injector,
  afterNextRender,
  computed,
  effect,
  inject,
  linkedSignal,
  signal,
  viewChild,
  type WritableSignal,
} from '@angular/core';
import { RouterLink } from '@angular/router';
import { AccountsService } from '../../accounts.service';
import { CategoriesService } from '../../categories.service';
import { importFailure } from '../../imports.service';
import { SimilarRows, Transaction } from '../../models/transaction';
import { PeopleService } from '../../people.service';
import { TransactionsService } from '../../transactions.service';
import { TransfersService } from '../../transfers.service';
import { Badge } from '../badge';
import { IsoDatePipe, formatIsoDate } from '../date';
import { Icon } from '../icon';
import { LinkPanel, LinkedEvent } from '../link-panel/link-panel';
import { Money } from '../money';
import { FLAG_TEXT, markText } from '../row-text';
import { SimilarPanel } from '../similar-panel/similar-panel';

export const NOTE_MAX = 500;

// Where a save was refused for want of a session; that part shows Retry.
type Part = 'category' | 'person' | 'note' | 'similar' | 'undo';

// What TxList hands the dialog: the row, and how to tell the list that something changed.
export interface TxDetailData {
  row: Transaction;
  changed: () => void; // a category, person, note or link changed: the totals elsewhere may move
  reload: () => void; // the list's rows are out of date; load the page again, quietly
}

// The category or person the user just chose, and the rows that look like the row they chose it for.
type Offer =
  | { kind: 'category'; key: string; label: string; similar: SimilarRows }
  | { kind: 'person'; id: number; label: string; similar: SimilarRows };

// A row's full details. The category, the person and the note are the user's own and are saved at once; the
// rows that look like it are offered and only the ticked ones are changed. "Link to my account" says the row
// moved money between the user's own accounts; nothing is linked until they choose Link.
@Component({
  selector: 'app-tx-detail',
  imports: [Badge, Icon, IsoDatePipe, LinkPanel, Money, RouterLink, SimilarPanel],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './tx-detail.scss',
  templateUrl: './tx-detail.html',
})
export class TxDetail {
  private readonly data = inject<TxDetailData>(DIALOG_DATA);
  protected readonly ref = inject<DialogRef<void>>(DialogRef);
  private readonly svc = inject(TransactionsService);
  private readonly transfers = inject(TransfersService);
  private readonly accounts = inject(AccountsService);
  protected readonly cats = inject(CategoriesService);
  protected readonly people = inject(PeopleService);
  private readonly injector = inject(Injector);

  protected readonly noteMax = NOTE_MAX;
  // The row as the list holds it now; kept as it was if a reload leaves it out of the filter.
  protected readonly row = linkedSignal<Transaction[], Transaction>({
    source: this.svc.items,
    computation: (items, prev) => items.find((t) => t.id === this.data.row.id) ?? prev?.value ?? this.data.row,
  });
  protected readonly accountName = computed(
    () => this.accounts.accounts().find((a) => a.id === this.row().account_id)?.name ?? 'Account ' + this.row().account_id,
  );
  protected readonly signedPaise = computed(() =>
    this.row().direction === 'debit' ? -this.row().amount_paise : this.row().amount_paise,
  );
  protected readonly notice = signal(''); // announced after a save
  // The part whose save the ended session refused, and how to send it once more. Nothing sends it by itself.
  protected readonly unsaved = signal<Part | null>(null);
  private again: (() => void) | null = null;

  protected readonly editingCategory = signal(false);
  protected readonly savingCategory = signal(false);
  protected readonly categoryProblem = signal('');

  protected readonly editingPerson = signal(false);
  protected readonly savingPerson = signal(false);
  protected readonly personProblem = signal('');
  protected readonly newName = signal('');

  protected readonly draft = signal(this.data.row.note ?? '');
  protected readonly savingNote = signal(false);
  protected readonly noteProblem = signal('');
  protected readonly noteChanged = computed(() => this.draft().trim() !== (this.row().note ?? ''));

  protected readonly offer = signal<Offer | null>(null);
  protected readonly offerProblem = signal('');
  protected readonly applying = signal(false);

  protected readonly linking = signal(false); // the link panel is open
  protected readonly undoLink = signal<number | null>(null); // the link just made, which Undo removes
  protected readonly undoProblem = signal('');

  private readonly categoryEditor = viewChild<ElementRef<HTMLSelectElement>>('categoryEditor');
  private readonly personEditor = viewChild<ElementRef<HTMLSelectElement>>('personEditor');
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);

  constructor() {
    this.people.load();
    // A list that opens takes the focus.
    effect(() => this.categoryEditor()?.nativeElement.focus());
    effect(() => this.personEditor()?.nativeElement.focus());
  }

  protected flagText = FLAG_TEXT;
  protected markText = markText;

  protected get date(): string {
    return formatIsoDate(this.row().txn_date);
  }

  // The row's own copy of the answer replaces it in the list; the list's totals elsewhere may move.
  private put(row: Transaction) {
    this.row.set(row);
    this.svc.replace(row);
    this.data.changed();
  }

  private refocus(control: string) {
    afterNextRender(() => this.host.nativeElement.querySelector<HTMLElement>(`[data-${control}]`)?.focus(), {
      injector: this.injector,
    });
  }

  // A refusal for want of a session keeps what was chosen or typed and offers Retry; any other has its own reason.
  private failed(part: Part, err: HttpErrorResponse, problem: WritableSignal<string>, again: () => void) {
    const failure = importFailure(err);
    if (failure.code === 'not_signed_in') {
      problem.set('Not saved');
      this.unsaved.set(part);
      this.again = again;
    } else {
      problem.set(failure.message);
    }
  }

  protected retry() {
    const again = this.again;
    this.again = null;
    this.unsaved.set(null);
    again?.();
  }

  private clearMessages() {
    this.notice.set('');
    this.undoLink.set(null);
    this.undoProblem.set('');
  }

  protected plural(n: number): string {
    return n === 1 ? 'row' : 'rows';
  }

  protected copy() {
    void navigator.clipboard?.writeText(this.row().narration).catch(() => undefined);
    this.notice.set('Narration copied.');
  }

  protected toggleCategory() {
    this.categoryProblem.set('');
    this.editingCategory.update((v) => !v);
  }

  protected cancelCategory(e: Event) {
    e.stopPropagation(); // Escape closes the list, not the dialog
    this.editingCategory.set(false);
    this.categoryProblem.set('');
    this.refocus('change-category');
  }

  // The list is a plain select: picking an entry is the decision, so it is saved at once.
  protected chooseCategory(e: Event) {
    const key = (e.target as HTMLSelectElement).value;
    if (key) this.saveCategory(key);
  }

  private saveCategory(key: string) {
    if (this.savingCategory()) return;
    const t = this.row();
    this.savingCategory.set(true);
    this.categoryProblem.set('');
    this.unsaved.set(null);
    this.svc.setCategory(t.id, key).subscribe({
      next: (row) => {
        this.savingCategory.set(false);
        this.put(row);
        this.editingCategory.set(false);
        this.offer.set(null);
        this.clearMessages();
        this.notice.set(`Set ${this.cats.label(key)} on the row of ${formatIsoDate(row.txn_date)}.`);
        this.refocus('change-category');
        this.lookUpSimilar({ kind: 'category', key, label: this.cats.label(key) });
      },
      error: (err: HttpErrorResponse) => {
        this.savingCategory.set(false);
        this.failed('category', err, this.categoryProblem, () => this.saveCategory(key));
      },
    });
  }

  protected togglePerson() {
    this.personProblem.set('');
    this.editingPerson.update((v) => !v);
  }

  protected cancelPerson(e: Event) {
    e.stopPropagation();
    this.editingPerson.set(false);
    this.personProblem.set('');
    this.refocus('change-person');
  }

  protected choosePerson(e: Event) {
    const value = (e.target as HTMLSelectElement).value;
    if (value) this.savePerson(Number(value));
  }

  protected clearPerson() {
    this.savePerson(null);
  }

  protected typeName(e: Event) {
    this.newName.set((e.target as HTMLInputElement).value);
  }

  // A name already there, in any case, is that person: the API returns the existing one.
  protected addPerson() {
    const name = this.newName().trim();
    if (!name || this.savingPerson()) return;
    this.savingPerson.set(true);
    this.personProblem.set('');
    this.unsaved.set(null);
    this.people.add(name).subscribe({
      next: (p) => {
        this.savingPerson.set(false);
        this.newName.set('');
        this.savePerson(p.id);
      },
      error: (err: HttpErrorResponse) => {
        this.savingPerson.set(false);
        this.failed('person', err, this.personProblem, () => this.addPerson());
      },
    });
  }

  private savePerson(id: number | null) {
    if (this.savingPerson()) return;
    const t = this.row();
    this.savingPerson.set(true);
    this.personProblem.set('');
    this.unsaved.set(null);
    this.svc.setPerson(t.id, id).subscribe({
      next: (row) => {
        this.savingPerson.set(false);
        this.put(row);
        this.editingPerson.set(false);
        this.offer.set(null);
        this.clearMessages();
        this.refocus('change-person');
        if (id === null || row.person_name === null) {
          this.notice.set(`Cleared the person on the row of ${formatIsoDate(row.txn_date)}.`);
          return;
        }
        this.notice.set(`Set ${row.person_name} on the row of ${formatIsoDate(row.txn_date)}.`);
        this.lookUpSimilar({ kind: 'person', id, label: row.person_name });
      },
      error: (err: HttpErrorResponse) => {
        this.savingPerson.set(false);
        this.failed('person', err, this.personProblem, () => this.savePerson(id));
      },
    });
  }

  protected typeNote(e: Event) {
    this.draft.set((e.target as HTMLTextAreaElement).value);
  }

  protected saveNote() {
    if (this.savingNote() || !this.noteChanged()) return;
    this.sendNote(this.draft().trim() || null);
  }

  protected clearNote() {
    if (this.savingNote()) return;
    this.sendNote(null);
  }

  private sendNote(note: string | null) {
    this.savingNote.set(true);
    this.noteProblem.set('');
    this.unsaved.set(null);
    this.svc.setNote(this.row().id, note).subscribe({
      next: (row) => {
        this.savingNote.set(false);
        this.put(row);
        this.draft.set(row.note ?? '');
        this.notice.set(row.note ? 'Note saved.' : 'Note cleared.');
      },
      error: (err: HttpErrorResponse) => {
        this.savingNote.set(false);
        this.failed('note', err, this.noteProblem, () => this.sendNote(note));
      },
    });
  }

  private lookUpSimilar(pick: { kind: 'category'; key: string; label: string } | { kind: 'person'; id: number; label: string }) {
    this.svc.similar(this.row().id, pick.kind).subscribe({
      next: (similar) => {
        if (similar.count === 0) return;
        this.offerProblem.set('');
        this.offer.set({ ...pick, similar });
      },
      error: () => this.notice.update((n) => n + ' Could not look for similar rows.'),
    });
  }

  protected offerHeading(o: Offer): string {
    return `Also apply ${o.label} to ${o.similar.count} similar ${this.plural(o.similar.count)}?`;
  }

  protected dismissOffer() {
    this.offer.set(null);
    this.offerProblem.set('');
  }

  // Sends the ticked rows, in the order listed, and no others.
  protected apply(ids: number[]) {
    const o = this.offer();
    if (!o || this.applying()) return;
    this.applying.set(true);
    this.offerProblem.set('');
    this.unsaved.set(null);
    const sent =
      o.kind === 'category'
        ? this.svc.applySimilar(this.row().id, o.key, ids)
        : this.svc.applySimilarPerson(this.row().id, o.id, ids);
    sent.subscribe({
      next: (r) => {
        this.applying.set(false);
        this.offer.set(null);
        this.clearMessages();
        this.notice.set(`Set ${o.label} on ${r.changed} more ${this.plural(r.changed)}.`);
        this.data.reload();
        this.data.changed();
      },
      error: (e: HttpErrorResponse) => {
        this.applying.set(false);
        this.failed('similar', e, this.offerProblem, () => this.apply(ids));
        if (importFailure(e).code === 'rows_changed') this.refreshOffer(o);
      },
    });
  }

  // The rows changed since the list was shown: nothing was sent, so show the list as it is now.
  private refreshOffer(o: Offer) {
    this.svc.similar(this.row().id, o.kind).subscribe({
      next: (similar) => {
        if (similar.count === 0) {
          this.offer.set(null);
          this.notice.set('No similar rows are left to change.');
          return;
        }
        this.offer.set({ ...o, similar });
      },
      error: () => undefined,
    });
  }

  protected openLink() {
    this.clearMessages();
    this.linking.set(true);
  }

  protected closeLink() {
    this.linking.set(false);
    this.refocus('link');
  }

  protected linkLabel(): string {
    return 'Link the ' + this.date + ' row to my account';
  }

  protected linkedNow(e: LinkedEvent) {
    const t = this.row();
    this.linking.set(false);
    this.put({ ...t, transfer_link_id: e.linkId, transfer_status: 'confirmed' });
    if (e.other) this.svc.setTransfer(e.other.id, e.linkId, 'confirmed'); // a no-op when it is not on this page
    this.clearMessages();
    this.undoLink.set(e.linkId);
    const to = e.other
      ? `the ${formatIsoDate(e.other.txn_date)} row in ${this.nameOf(e.other.account_id)}`
      : this.nameOf(e.accountId);
    this.notice.set(
      `Linked the ${formatIsoDate(t.txn_date)} row to ${to}. It is now left out of spending and income totals.`,
    );
    this.refocus('mark');
  }

  private nameOf(id: number | null): string {
    return this.accounts.accounts().find((a) => a.id === id)?.name ?? 'Account ' + id;
  }

  protected undoLast() {
    const id = this.undoLink();
    if (id === null) return;
    this.clearMessages();
    this.unsaved.set(null);
    this.transfers.unlink(id).subscribe({
      next: () => {
        const held = this.svc.items().filter((t) => t.transfer_link_id === id);
        for (const r of held) this.svc.setTransfer(r.id, null, null);
        this.row.update((r) => (r.transfer_link_id === id ? { ...r, transfer_link_id: null, transfer_status: null } : r));
        this.data.changed();
        this.refocus('link');
        this.notice.set('Link removed.');
      },
      error: (e: HttpErrorResponse) => {
        this.failed('undo', e, this.undoProblem, () => this.undoLast());
        if (this.unsaved() === 'undo') this.undoLink.set(id);
        else this.data.reload();
      },
    });
  }

  // A link to the Transfers page leaves the dialog behind.
  protected leave() {
    this.ref.close();
  }

  protected staleRows() {
    this.data.reload();
  }
}
