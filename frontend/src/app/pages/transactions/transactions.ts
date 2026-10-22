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
import { AccountsService } from '../../accounts.service';
import { CategoriesService } from '../../categories.service';
import { importFailure } from '../../imports.service';
import { RowFlag, SimilarRows, Transaction, TransactionFilter } from '../../models/transaction';
import { Badge } from '../../shared/badge';
import { IsoDatePipe, formatIsoDate } from '../../shared/date';
import { EmptyState } from '../../shared/empty-state';
import { Icon } from '../../shared/icon';
import { Money } from '../../shared/money';
import { NO_FILTER, PAGE_SIZES, TransactionsService, UNCATEGORISED } from '../../transactions.service';

// What a flag means, in words; a flag is never shown by colour alone.
const FLAG_TEXT: Record<RowFlag, string> = {
  'balance-break': 'Balance break: the balance does not follow from the row before',
  'long-narration': 'Long narration: it may hold text that is not part of this row',
  'header-text': 'Header text: a statement heading read as a row',
};

// The category the user just chose and the rows that look like the row they chose it for.
interface Offer {
  source: Transaction;
  categoryKey: string;
  similar: SimilarRows;
}

// The rows of every account, newest first, with the bank's own columns: date, narration, debit,
// credit and the running balance as printed. Filters are sent to the API, which does the filtering.
// A category chosen here is the user's own (manual, locked). The rows that look like it are listed
// first, and only the ticked ones the user applies it to are sent.
@Component({
  selector: 'app-transactions',
  imports: [Badge, EmptyState, Icon, IsoDatePipe, Money],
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
  protected readonly active = computed(() => {
    const f = this.filter();
    return (
      f.account_id !== null || f.date_from !== '' || f.date_to !== '' || f.category !== '' || f.flagged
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
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly injector = inject(Injector);

  constructor() {
    // A list or panel that opens takes the focus; the panel's safe choice is "only this row".
    effect(() => this.editor()?.nativeElement.focus());
    effect(() => this.dismiss()?.nativeElement.focus());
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

  protected reload() {
    this.svc.load(this.filter(), this.svc.offset());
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

  // The row's change button takes the focus back once the list has closed.
  private refocus(id: number) {
    afterNextRender(
      () => this.host.nativeElement.querySelector<HTMLElement>(`[data-change="${id}"]`)?.focus(),
      { injector: this.injector },
    );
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
