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
  untracked,
} from '@angular/core';
import { AccountsService } from '../../accounts.service';
import { CategoriesService } from '../../categories.service';
import { RowFlag, Transaction, TransactionFilter } from '../../models/transaction';
import { DEFAULT_PAGE_SIZE, NO_FILTER, TransactionsService } from '../../transactions.service';
import { dayLabel } from '../date';
import { EmptyState } from '../empty-state';
import { Icon } from '../icon';
import { Money } from '../money';
import { FLAG_TEXT, hueOf, initials, markText } from '../row-text';
import { FRAME_CONFIG } from '../dialog-frame';
import { TxDetail, TxDetailData } from '../tx-detail/tx-detail';
import { ImportLauncher } from '../open-import';
import { LoadFailure } from '../load-failure';

// Rows with the essentials only: a circle, the description, category, account and one signed amount, under a
// heading for each day. A row says in words when the totals leave its amount out. A row opens its full
// details in a dialog. Each list has its own TransactionsService, so the Transactions page and every
// dashboard dialog keep their own page. Filters are the caller's; the list sends them to the API.
@Component({
  selector: 'app-tx-list',
  imports: [LoadFailure, EmptyState, Icon, Money],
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
  protected readonly importer = inject(ImportLauncher);
  protected readonly cats = inject(CategoriesService);
  private readonly accounts = inject(AccountsService);
  private readonly dialog = inject(Dialog);
  private readonly injector = inject(Injector);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);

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
  // How many rows Show more adds: a full page, or what is left.
  protected readonly nextCount = computed(() => Math.min(DEFAULT_PAGE_SIZE, this.svc.remaining()));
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
  protected initials = initials;
  protected hue = hueOf;

  // What the columns hold, for the width where they are folded under the description.
  protected narrow(t: Transaction): string {
    const category = t.category_key ? this.cats.label(t.category_key) : '';
    return [category, this.showAccount() ? this.accountName(t.account_id) : ''].filter(Boolean).join(' · ');
  }

  // The rows shown are asked for again, as many as there are, so a change does not drop the ones added by Show more.
  protected reload(quiet = false) {
    this.svc.load(this.filter(), quiet, Math.max(DEFAULT_PAGE_SIZE, this.svc.items().length));
  }

  protected more() {
    this.svc.loadMore(this.filter());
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
      ...FRAME_CONFIG,
      // Found when the dialog closes, not now: the list may have been drawn again behind it, and the button
      // that opened it is then a new element.
      restoreFocus: `[data-open="${t.id}"]`,
    });
  }
}
