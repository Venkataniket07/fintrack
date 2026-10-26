import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  Injector,
  OnInit,
  afterNextRender,
  computed,
  effect,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { RouterLink } from '@angular/router';
import { AccountsService, LoadState, apiReason } from '../../accounts.service';
import { CategoriesService } from '../../categories.service';
import { importFailure } from '../../imports.service';
import { AccountValues } from '../../models/account';
import {
  LinkCandidates,
  RowFlag,
  SimilarRows,
  Transaction,
  TransactionFilter,
  TransferFilter,
  TransferMark,
} from '../../models/transaction';
import { Badge } from '../../shared/badge';
import { IsoDatePipe, formatIsoDate } from '../../shared/date';
import { EmptyState } from '../../shared/empty-state';
import { Icon } from '../../shared/icon';
import { Money } from '../../shared/money';
import { NO_FILTER, PAGE_SIZES, TransactionsService, UNCATEGORISED } from '../../transactions.service';
import { TransfersService } from '../../transfers.service';
import { AccountForm } from '../accounts/account-form';

// What a flag means, in words; a flag is never shown by colour alone.
const FLAG_TEXT: Record<RowFlag, string> = {
  'balance-break': 'Balance break: the balance does not follow from the row before',
  'long-narration': 'Long narration: it may hold text that is not part of this row',
  'header-text': 'Header text: a statement heading read as a row',
};

// What the transfer filter offers, in words.
const TRANSFER_OPTIONS: readonly { value: TransferFilter; label: string }[] = [
  { value: '', label: 'All rows' },
  { value: 'none', label: 'Not in a transfer' },
  { value: 'suggested', label: 'Suggested, not yet applied' },
  { value: 'confirmed', label: 'Confirmed' },
];

// A refusal that means the rows on screen are out of date: nothing was linked, so show them as they are now.
const STALE = ['already_linked', 'transaction_not_found'];

// The category the user just chose and the rows that look like the row they chose it for.
interface Offer {
  source: Transaction;
  categoryKey: string;
  similar: SimilarRows;
}

// The rows of every account, newest first, with the bank's own columns: date, narration, debit,
// credit and the running balance as printed. Filters are sent to the API, which does the filtering.
// A category chosen here is the user's own (manual, locked). The rows that look like it are listed
// first, and only the ticked ones the user applies it to are sent. A row in a transfer says so in
// words; "Link to my account" lets the user say a row moved money to an account of theirs, and
// nothing is linked until they choose Link.
@Component({
  selector: 'app-transactions',
  imports: [AccountForm, Badge, EmptyState, Icon, IsoDatePipe, Money, RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './transactions.scss',
  templateUrl: './transactions.html',
})
export class Transactions implements OnInit {
  protected readonly svc = inject(TransactionsService);
  protected readonly accounts = inject(AccountsService);
  protected readonly cats = inject(CategoriesService);

  protected readonly filter = signal<TransactionFilter>(NO_FILTER);
  protected readonly uncategorised = UNCATEGORISED;
  protected readonly pageSizes = PAGE_SIZES;
  protected readonly transferOptions = TRANSFER_OPTIONS;
  protected readonly active = computed(() => {
    const f = this.filter();
    return (
      f.account_id !== null ||
      f.date_from !== '' ||
      f.date_to !== '' ||
      f.category !== '' ||
      f.flagged ||
      f.transfer !== ''
    );
  });
  protected readonly first = computed(() => this.svc.offset() + 1);
  protected readonly last = computed(() => this.svc.offset() + this.svc.items().length);
  protected readonly hasNext = computed(() => this.svc.offset() + this.svc.pageSize() < this.svc.total());
  private readonly accountNames = computed(
    () => new Map(this.accounts.accounts().map((a) => [a.id, a.name])),
  );

  protected readonly editing = signal<number | null>(null); // the row whose category list is open
  protected readonly saving = signal(false);
  protected readonly problem = signal(''); // why the last save failed, beside its row
  protected readonly notice = signal(''); // announced after a save
  protected readonly offer = signal<Offer | null>(null);
  protected readonly picked = signal<ReadonlySet<number>>(new Set());
  protected readonly offerProblem = signal('');
  protected readonly applying = signal(false);
  protected readonly allPicked = computed(
    () => (this.offer()?.similar.items.length ?? 0) === this.picked().size,
  );
  private readonly editor = viewChild<ElementRef<HTMLSelectElement>>('editor');
  private readonly dismiss = viewChild<ElementRef<HTMLButtonElement>>('dismiss');
  private readonly linkPicker = viewChild<ElementRef<HTMLSelectElement>>('linkPicker');
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly injector = inject(Injector);

  private readonly transfers = inject(TransfersService);
  protected readonly linking = signal<Transaction | null>(null); // the row "Link to my account" is open for
  protected readonly linkMode = signal<'account' | 'row'>('account'); // what the row is linked to
  protected readonly linkChoice = signal(''); // the picked account id, as the select holds it
  protected readonly pickedRow = signal<number | null>(null); // the picked row, in the row mode
  protected readonly candState = signal<LoadState>('loading');
  protected readonly candidates = signal<LinkCandidates>({ count: 0, items: [] });
  protected readonly linkBusy = signal(false);
  protected readonly linkProblem = signal('');
  protected readonly adding = signal(false); // the account form is open
  protected readonly creating = signal(false);
  protected readonly createProblem = signal('');
  protected readonly undoLink = signal<number | null>(null); // the link just made, which Undo removes
  protected readonly undoProblem = signal(''); // why an undo failed
  // Every account but the row's own: a transfer needs two different accounts.
  protected readonly linkTargets = computed(() =>
    this.accounts.accounts().filter((a) => a.id !== this.linking()?.account_id),
  );
  protected readonly confirmedCount = computed(() => this.markCount('confirmed'));
  protected readonly suggestedCount = computed(() => this.markCount('suggested'));
  // The note's link goes to what needs a decision first.
  protected readonly noteStatus = computed<TransferMark>(() => (this.suggestedCount() ? 'suggested' : 'confirmed'));
  protected readonly canLink = computed(() =>
    this.linkMode() === 'account' ? this.linkChoice() !== '' : this.pickedRow() !== null,
  );

  constructor() {
    // A list or panel that opens takes the focus; the panel's safe choice is "only this row".
    effect(() => this.editor()?.nativeElement.focus());
    effect(() => this.dismiss()?.nativeElement.focus());
    effect(() => this.linkPicker()?.nativeElement.focus());
  }

  ngOnInit() {
    this.accounts.load();
    this.cats.load();
    this.svc.load(this.filter());
  }

  protected accountName(id: number): string {
    return this.accountNames().get(id) ?? 'Account ' + id;
  }

  protected flagText(flag: RowFlag): string {
    return FLAG_TEXT[flag];
  }

  // A filter change starts again from the first page.
  protected set(patch: Partial<TransactionFilter>) {
    this.filter.update((f) => ({ ...f, ...patch }));
    this.svc.load(this.filter());
  }

  protected clear() {
    this.filter.set(NO_FILTER);
    this.svc.load(NO_FILTER);
  }

  protected reload(quiet = false) {
    this.svc.load(this.filter(), this.svc.offset(), quiet);
  }

  protected page(delta: 1 | -1) {
    this.svc.load(this.filter(), Math.max(0, this.svc.offset() + delta * this.svc.pageSize()));
  }

  // A new page size starts again from the first page, with the filters kept.
  protected pickSize(e: Event) {
    this.svc.pageSize.set(Number((e.target as HTMLSelectElement).value));
    this.svc.load(this.filter());
  }

  protected pickAccount(e: Event) {
    const value = (e.target as HTMLSelectElement).value;
    this.set({ account_id: value === '' ? null : Number(value) });
  }

  protected pickFrom(e: Event) {
    this.set({ date_from: (e.target as HTMLInputElement).value });
  }

  protected pickTo(e: Event) {
    this.set({ date_to: (e.target as HTMLInputElement).value });
  }

  protected pickCategory(e: Event) {
    this.set({ category: (e.target as HTMLSelectElement).value });
  }

  protected pickTransfer(e: Event) {
    const value = (e.target as HTMLSelectElement).value;
    this.set({ transfer: TRANSFER_OPTIONS.find((o) => o.value === value)?.value ?? '' });
  }

  protected pickFlagged(e: Event) {
    this.set({ flagged: (e.target as HTMLInputElement).checked });
  }

  protected toggleEdit(t: Transaction) {
    this.problem.set('');
    this.editing.set(this.editing() === t.id ? null : t.id);
  }

  protected cancelEdit(t: Transaction) {
    this.editing.set(null);
    this.problem.set('');
    this.refocus(t.id);
  }

  // The list is a plain select: picking an entry is the decision, so it is saved at once.
  protected choose(t: Transaction, e: Event) {
    const key = (e.target as HTMLSelectElement).value;
    if (!key || this.saving()) return;
    this.saving.set(true);
    this.problem.set('');
    this.svc.setCategory(t.id, key).subscribe({
      next: (row) => {
        this.saving.set(false);
        this.svc.replace(row);
        this.editing.set(null);
        this.offer.set(null);
        this.clearLinkMessages();
        this.notice.set(`Set ${this.cats.label(key)} on the row of ${formatIsoDate(row.txn_date)}.`);
        this.refocus(row.id);
        this.lookUpSimilar(row, key);
      },
      error: (err: HttpErrorResponse) => {
        this.saving.set(false);
        this.problem.set(importFailure(err).message);
      },
    });
  }

  private lookUpSimilar(row: Transaction, key: string) {
    this.svc.similar(row.id).subscribe({
      next: (similar) => {
        if (similar.count === 0) return;
        this.picked.set(new Set(similar.items.map((i) => i.id)));
        this.offerProblem.set('');
        this.offer.set({ source: row, categoryKey: key, similar });
      },
      error: () => this.notice.update((n) => n + ' Could not look for similar rows.'),
    });
  }

  protected plural(n: number): string {
    return n === 1 ? 'row' : 'rows';
  }

  protected toggle(id: number) {
    this.picked.update((s) => {
      const next = new Set(s);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  }

  protected toggleAll() {
    const items = this.offer()?.similar.items ?? [];
    this.picked.set(this.allPicked() ? new Set() : new Set(items.map((i) => i.id)));
  }

  protected dismissOffer() {
    this.offer.set(null);
    this.offerProblem.set('');
  }

  // Sends the ticked rows, in the order listed, and no others.
  protected apply() {
    const o = this.offer();
    if (!o || this.applying()) return;
    const ids = o.similar.items.map((i) => i.id).filter((id) => this.picked().has(id));
    if (ids.length === 0) return;
    this.applying.set(true);
    this.offerProblem.set('');
    this.svc.applySimilar(o.source.id, o.categoryKey, ids).subscribe({
      next: (r) => {
        this.applying.set(false);
        this.offer.set(null);
        this.clearLinkMessages();
        this.notice.set(`Set ${this.cats.label(o.categoryKey)} on ${r.changed} more ${this.plural(r.changed)}.`);
        this.svc.load(this.filter(), this.svc.offset(), true);
      },
      error: (e: HttpErrorResponse) => {
        this.applying.set(false);
        const failure = importFailure(e);
        this.offerProblem.set(failure.message);
        if (failure.code === 'rows_changed') this.refreshOffer(o);
      },
    });
  }

  // The rows changed since the list was shown: nothing was sent, so show the list as it is now.
  private refreshOffer(o: Offer) {
    this.svc.similar(o.source.id).subscribe({
      next: (similar) => {
        if (similar.count === 0) {
          this.offer.set(null);
          this.notice.set('No similar rows are left to change.');
          return;
        }
        this.picked.set(new Set(similar.items.map((i) => i.id)));
        this.offer.set({ ...o, similar });
      },
      error: () => undefined,
    });
  }

  // The row's button (or its transfer mark) takes the focus back once a list or panel has closed.
  private refocus(id: number, control: 'change' | 'link' | 'mark' = 'change') {
    afterNextRender(
      () => this.host.nativeElement.querySelector<HTMLElement>(`[data-${control}="${id}"]`)?.focus(),
      { injector: this.injector },
    );
  }

  private markCount(mark: TransferMark): number {
    return this.svc.items().filter((t) => t.transfer_status === mark).length;
  }

  // What the transfer marks on this page mean for the totals, in words.
  protected transferNote(mark: TransferMark): string {
    const n = mark === 'confirmed' ? this.confirmedCount() : this.suggestedCount();
    const kind = mark === 'confirmed' ? 'confirmed' : 'suggested';
    const rows =
      n === 1
        ? `1 row on this page is in a ${kind} transfer`
        : `${n} rows on this page are in ${kind} transfers`;
    return mark === 'confirmed'
      ? `${rows}, left out of spending and income totals.`
      : `${rows}, not yet applied.`;
  }

  protected markText(mark: TransferMark): string {
    return mark === 'confirmed'
      ? 'Transfer: confirmed, left out of totals'
      : 'Transfer: suggested, not yet applied';
  }

  protected linkLabel(t: Transaction): string {
    return 'Link the ' + formatIsoDate(t.txn_date) + ' row to my account';
  }

  protected openLink(t: Transaction) {
    this.clearLinkMessages();
    this.linking.set(t);
    this.linkMode.set('account');
    this.linkChoice.set('');
    this.pickedRow.set(null);
    this.linkProblem.set('');
    this.adding.set(false);
    this.createProblem.set('');
  }

  // Account: an own account with no statement. Row: the matching row of another account, which the API lists.
  protected setMode(mode: 'account' | 'row') {
    if (this.linkBusy() || this.linkMode() === mode) return;
    this.linkMode.set(mode);
    this.linkProblem.set('');
    this.pickedRow.set(null);
    if (mode === 'row') this.loadCandidates();
  }

  protected loadCandidates() {
    const t = this.linking();
    if (!t) return;
    this.candState.set('loading');
    this.svc.linkCandidates(t.id).subscribe({
      next: (c) => {
        if (this.linking()?.id !== t.id) return; // the panel moved on
        this.candidates.set(c);
        this.candState.set('ready');
      },
      error: () => {
        if (this.linking()?.id === t.id) this.candState.set('error');
      },
    });
  }

  protected closeLink() {
    const t = this.linking();
    this.linking.set(null);
    this.adding.set(false);
    if (t) this.refocus(t.id, 'link');
  }

  protected pickLinkAccount(e: Event) {
    this.linkChoice.set((e.target as HTMLSelectElement).value);
  }

  // A new account is only selected here; the user still chooses Link.
  protected createAccount(values: AccountValues) {
    if (this.creating()) return;
    this.creating.set(true);
    this.createProblem.set('');
    this.accounts.create(values).subscribe({
      next: (created) => {
        this.creating.set(false);
        this.adding.set(false);
        this.linkChoice.set(String(created.id));
        this.notice.set(`Added ${created.name}. Choose Link to use it.`);
      },
      error: (e: HttpErrorResponse) => {
        this.creating.set(false);
        this.createProblem.set(apiReason(e));
      },
    });
  }

  // The user's own link, confirmed at once. It is undone by removing it.
  protected link() {
    const t = this.linking();
    if (!t || this.linkBusy()) return;
    const byRow = this.linkMode() === 'row';
    const other = byRow ? this.candidates().items.find((c) => c.id === this.pickedRow()) : undefined;
    const accountId = Number(this.linkChoice());
    if (byRow ? !other : !accountId) return;
    this.linkBusy.set(true);
    this.linkProblem.set('');
    const body = other
      ? { transaction_id: t.id, other_transaction_id: other.id }
      : { transaction_id: t.id, account_id: accountId };
    this.transfers.linkManually(body).subscribe({
      next: (made) => {
        this.linkBusy.set(false);
        this.linking.set(null);
        this.svc.setTransfer(t.id, made.id, 'confirmed');
        if (other) this.svc.setTransfer(other.id, made.id, 'confirmed'); // a no-op when it is not on this page
        this.undoLink.set(made.id);
        const to = other
          ? `the ${formatIsoDate(other.txn_date)} row in ${this.accountName(other.account_id)}`
          : this.accountName(accountId);
        this.notice.set(
          `Linked the ${formatIsoDate(t.txn_date)} row to ${to}. It is now left out of spending and income totals.`,
        );
        this.refocus(t.id, 'mark');
      },
      error: (e: HttpErrorResponse) => {
        this.linkBusy.set(false);
        const failure = importFailure(e);
        this.linkProblem.set(failure.message);
        // A row is in a link already: show the page, and the rows that fit, as they are now.
        if (STALE.includes(failure.code)) {
          this.reload(true);
          if (byRow) {
            this.pickedRow.set(null);
            this.loadCandidates();
          }
        }
      },
    });
  }

  protected undoLast() {
    const id = this.undoLink();
    if (id === null) return;
    this.clearLinkMessages();
    this.transfers.unlink(id).subscribe({
      next: () => {
        const held = this.svc.items().filter((t) => t.transfer_link_id === id);
        for (const row of held) this.svc.setTransfer(row.id, null, null);
        if (held[0]) this.refocus(held[0].id, 'link');
        this.notice.set('Link removed.');
      },
      error: (e: HttpErrorResponse) => {
        this.undoProblem.set(importFailure(e).message);
        this.reload(true);
      },
    });
  }

  private clearLinkMessages() {
    this.notice.set('');
    this.undoProblem.set('');
    this.undoLink.set(null);
  }

  protected changeLabel(t: Transaction): string {
    return 'Change category of the ' + formatIsoDate(t.txn_date) + ' row';
  }

  protected copy(t: Transaction) {
    void navigator.clipboard?.writeText(t.narration).catch(() => undefined);
  }

  protected copyLabel(t: Transaction): string {
    return 'Copy narration of ' + formatIsoDate(t.txn_date) + ' row';
  }
}
