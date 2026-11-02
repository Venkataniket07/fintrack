import { Dialog } from '@angular/cdk/dialog';
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  Injector,
  OnInit,
  computed,
  effect,
  inject,
  input,
  output,
  signal,
  untracked,
} from '@angular/core';
import { RouterLink } from '@angular/router';
import { AccountsService } from '../../accounts.service';
import { CategoriesService } from '../../categories.service';
import { RowFlag, Transaction, TransactionFilter, TransferMark } from '../../models/transaction';
import { NO_FILTER, PAGE_SIZES, TransactionsService } from '../../transactions.service';
import { Badge } from '../badge';
import { dayLabel } from '../date';
import { EmptyState } from '../empty-state';
import { Icon } from '../icon';
import { Money } from '../money';
import { FLAG_TEXT, markText } from '../row-text';
import { TxDetail, TxDetailData } from '../tx-detail/tx-detail';

// Rows with the essentials only: description, category, account and one signed amount, under a heading for each
// day. A row says in words when the totals leave its amount out. A row opens its full
// details in a dialog. Each list has its own TransactionsService, so the Transactions page and every
// dashboard dialog keep their own page. Filters are the caller's; the list sends them to the API.
@Component({
  selector: 'app-tx-list',
  imports: [Badge, EmptyState, Icon, Money, RouterLink],
  providers: [TransactionsService],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './tx-list.scss',
  templateUrl: './tx-list.html',
})
export class TxList implements OnInit {
  readonly filter = input<TransactionFilter>(NO_FILTER);
  // The caller fixed the filter (a dashboard line): an empty list is not the user's filters.
  readonly locked = input(false);
  // A row was changed or linked in the details: totals elsewhere may have moved.
  readonly changed = output<void>();

  protected readonly svc = inject(TransactionsService);
  protected readonly cats = inject(CategoriesService);
  private readonly accounts = inject(AccountsService);
  private readonly dialog = inject(Dialog);
  private readonly injector = inject(Injector);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);

  protected readonly pageSizes = PAGE_SIZES;
  protected readonly pageProblem = signal('');
  protected readonly showAccount = computed(() => this.filter().account_id === null);
  // A filter other than the dates: what an empty result is blamed on first.
  protected readonly active = computed(() => {
    const f = this.filter();
    return (
      f.account_id !== null ||
      f.category !== '' ||
      f.flagged ||
      f.transfer !== '' ||
      f.direction !== '' ||
      f.kind !== ''
    );
  });
  protected readonly ranged = computed(() => this.filter().date_from !== '' || this.filter().date_to !== '');
  protected readonly first = computed(() => this.svc.offset() + 1);
  protected readonly last = computed(() => this.svc.offset() + this.svc.items().length);
  protected readonly hasNext = computed(() => this.svc.pageNumber() < this.svc.pageCount());
  protected readonly confirmedCount = computed(() => this.markCount('confirmed'));
  protected readonly suggestedCount = computed(() => this.markCount('suggested'));
  // The note's link goes to what needs a decision first.
  protected readonly noteStatus = computed<TransferMark>(() => (this.suggestedCount() ? 'suggested' : 'confirmed'));
  // The rows in the order the API gave them, under a heading for each run of rows with the same date.
  protected readonly days = computed(() => {
    const out: { date: string; label: string; rows: Transaction[] }[] = [];
    for (const t of this.svc.items()) {
      const last = out.at(-1);
      if (last?.date === t.txn_date) last.rows.push(t);
      else out.push({ date: t.txn_date, label: dayLabel(t.txn_date), rows: [t] });
    }
    return out;
  });
  protected readonly columns = computed(() => (this.showAccount() ? 4 : 3));
  private readonly accountNames = computed(() => new Map(this.accounts.accounts().map((a) => [a.id, a.name])));

  constructor() {
    // A new filter starts again from the first page.
    effect(() => {
      const f = this.filter();
      untracked(() => this.svc.load(f));
    });
  }

  ngOnInit() {
    this.accounts.load();
    this.cats.load();
  }

  protected accountName(id: number): string {
    return this.accountNames().get(id) ?? 'Account ' + id;
  }

  // The amount with its sign: money out is negative.
  protected signed(t: Transaction): number {
    return t.direction === 'debit' ? -t.amount_paise : t.amount_paise;
  }

  // A confirmed transfer, or a category the totals leave out: this amount is in no total.
  protected leftOut(t: Transaction): boolean {
    return t.transfer_status === 'confirmed' || this.cats.leavesOut(t.category_key);
  }

  protected flagTitle(flags: RowFlag[]): string {
    return flags.map((f) => FLAG_TEXT[f]).join('. ');
  }

  protected markText = markText;

  protected reload(quiet = false) {
    this.svc.load(this.filter(), this.svc.offset(), quiet);
  }

  private goTo(page: number) {
    this.pageProblem.set('');
    this.svc.load(this.filter(), (page - 1) * this.svc.pageSize());
  }

  protected toFirst() {
    this.goTo(1);
  }

  protected previous() {
    this.goTo(Math.max(1, this.svc.pageNumber() - 1));
  }

  protected next() {
    this.goTo(Math.min(this.svc.pageCount(), this.svc.pageNumber() + 1));
  }

  protected toLast() {
    this.goTo(this.svc.pageCount());
  }

  // A page typed by the user: only a whole number from 1 to the last page is sent.
  protected jump(input: HTMLInputElement) {
    const text = input.value.trim();
    const n = Number(text);
    const last = this.svc.pageCount();
    if (text === '' || !Number.isInteger(n) || n < 1 || n > last) {
      this.pageProblem.set(`Enter a page from 1 to ${last}.`);
      input.value = String(this.svc.pageNumber());
      return;
    }
    if (n !== this.svc.pageNumber()) this.goTo(n);
    else this.pageProblem.set('');
  }

  // A new page size starts again from the first page, with the filters kept.
  protected pickSize(e: Event) {
    this.svc.pageSize.set(Number((e.target as HTMLSelectElement).value));
    this.pageProblem.set('');
    this.svc.load(this.filter());
  }

  protected open(t: Transaction) {
    const data: TxDetailData = {
      row: t,
      changed: () => this.changed.emit(),
      reload: () => this.reload(true),
    };
    this.dialog.open(TxDetail, {
      data,
      injector: this.injector,
      panelClass: ['ft-dialog', 'ft-sheet'],
      backdropClass: 'ft-dialog-backdrop',
      ariaLabelledBy: 'tx-detail-title',
      // Found when the dialog closes, not now: the list may have been drawn again behind it, and the button
      // that opened it is then a new element.
      restoreFocus: `[data-open="${t.id}"]`,
    });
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
}
