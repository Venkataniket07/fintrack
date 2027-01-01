import { DIALOG_DATA, Dialog, DialogRef } from '@angular/cdk/dialog';
import { NgComponentOutlet } from '@angular/common';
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
  input,
  output,
  signal,
  untracked,
} from '@angular/core';
import { AccountsService } from '../../accounts.service';
import { CategoriesService } from '../../categories.service';
import { RowFlag, Transaction, TransactionFilter } from '../../models/transaction';
import { DEFAULT_PAGE_SIZE, NO_FILTER, TransactionsService } from '../../transactions.service';
import { categoryColour } from '../category-colour';
import { dayLabel } from '../date';
import { FRAME_CONFIG } from '../dialog-frame';
import { Icon } from '../icon';
import { LoadFailure } from '../load-failure';
import { mediaMatches } from '../media-matches';
import { Money } from '../money';
import { ImportLauncher } from '../open-import';
import { FLAG_PILL, FLAG_TEXT, hueOf, initials, markText } from '../row-text';
import { IN_PANE, TxDetail, TxDetailData } from '../tx-detail/tx-detail';
import { TxDetailHost } from '../tx-detail/tx-detail-host';

// Where the details of a row open: always in a popup (a dashboard line), or in a pane beside the list on a wide
// screen and in a popup on a narrower one (the Transactions page).
export type Inspector = 'dialog' | 'adaptive';

// The shell's desktop width: from here the page has room for the pane beside the list.
const PANE_QUERY = '(min-width: 1180px)';

// The skeleton rows of a list that is loading: as many as fit a first look, each the shape of a real row.
const SKELETONS = [0, 1, 2, 3, 4, 5];

// Rows with the essentials only: a circle, the payee, category, account and one signed amount, under a heading for
// each day. A row says in words when the totals leave its amount out. A row opens its full details in a pane or a
// popup. Each list has its own TransactionsService, so the Transactions page and every dashboard dialog keep their
// own page. Filters are the caller's; the list sends them to the API. A caller that has filters of its own projects
// them in (`[filters]`) so they sit above the list and, with the pane open, beside it.
@Component({
  selector: 'app-tx-list',
  imports: [LoadFailure, Icon, Money, NgComponentOutlet],
  providers: [TransactionsService],
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: {
    '[class.locked]': 'locked()',
    '[class.split]': 'paneOpen()',
    '[class.filtered-empty]': 'filteredEmpty()',
  },
  styleUrls: ['./tx-list.scss', './tx-list-states.scss'],
  templateUrl: './tx-list.html',
})
export class TxList implements OnInit {
  readonly filter = input<TransactionFilter>(NO_FILTER);
  // The caller fixed the filter (a dashboard line): an empty list is not the user's filters.
  readonly locked = input(false);
  readonly inspector = input<Inspector>('dialog');
  // The period the filter names, in words, and the filters on top of it, for the words of an empty list.
  readonly period = input('');
  readonly applied = input<string[]>([]);
  // The period before this one, when there is one to go back to.
  readonly canGoBack = input(false);
  // A row was changed or linked in the details: totals elsewhere may have moved.
  readonly changed = output<void>();
  readonly clearFilters = output<void>();
  readonly goBack = output<void>();

  protected readonly svc = inject(TransactionsService);
  protected readonly importer = inject(ImportLauncher);
  protected readonly cats = inject(CategoriesService);
  private readonly accounts = inject(AccountsService);
  private readonly dialog = inject(Dialog);
  private readonly injector = inject(Injector);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);

  protected readonly Detail = TxDetail;
  protected readonly skeletons = SKELETONS;

  // The row whose details are open, in the pane or in the popup that stands in for it. After a related payment is
  // followed it is that payment; `openedFrom` stays the list row it all began at, which keeps its mark and gets the
  // keyboard back, and `trail` holds the rows left behind, the last one first to come back.
  protected readonly selected = signal<Transaction | null>(null);
  protected readonly openedFrom = signal<number | null>(null);
  private readonly trail = signal<Transaction[]>([]);
  private readonly moved = signal<TxDetailData['moved']>(undefined);
  private readonly wide = mediaMatches(PANE_QUERY);
  protected readonly pane = computed(() => this.inspector() === 'adaptive' && this.wide());
  protected readonly paneOpen = computed(() => this.pane() && this.selected() !== null);
  private ref: DialogRef<void> | null = null;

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
      f.kind !== '' ||
      !!f.q
    );
  });
  protected readonly ranged = computed(
    () => this.filter().date_from !== '' || this.filter().date_to !== '',
  );
  // Loaded, and nothing to narrow it: there is nothing imported at all.
  protected readonly noData = computed(
    () =>
      this.svc.state() === 'ready' &&
      this.svc.total() === 0 &&
      !this.locked() &&
      !this.active() &&
      !this.ranged(),
  );
  // Loaded, and the filters in use left nothing: a host that shows them as chips can leave them out of sight.
  protected readonly filteredEmpty = computed(
    () => this.svc.state() === 'ready' && this.svc.total() === 0 && !this.locked() && this.active(),
  );
  // How many rows Show more adds: a full page, or what is left.
  protected readonly nextCount = computed(() => Math.min(DEFAULT_PAGE_SIZE, this.svc.remaining()));
  // What the line above the list says; empty until rows are loaded, so a count is never a guess.
  protected readonly count = computed(() => {
    if (this.svc.state() !== 'ready' || this.svc.total() === 0) return '';
    const total = this.svc.total();
    const noun = total === 1 ? 'transaction' : 'transactions';
    return this.svc.remaining() > 0
      ? `Showing ${this.svc.items().length} of ${total} ${noun}`
      : `${total} ${noun}`;
  });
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
  private readonly accountNames = computed(
    () => new Map(this.accounts.accounts().map((a) => [a.id, a.name])),
  );

  // What the details are given, in the pane or the popup. A new object for each row shown, which builds them again.
  private readonly detail = computed<TxDetailData | null>(() => {
    const row = this.selected();
    if (!row) return null;
    const back = this.trail().length > 0;
    return {
      row,
      changed: () => this.changed.emit(),
      reload: () => this.reload(true),
      open: (next) => this.follow(next),
      back: back ? () => this.back() : undefined,
      moved: this.moved(),
    };
  });

  // The pane's content gets the same things a popup does, plus a Close that shuts the pane.
  protected readonly paneInjector = computed(() => {
    const data = this.detail();
    if (!data || !this.pane()) return null;
    return Injector.create({
      parent: this.injector,
      providers: [
        { provide: DIALOG_DATA, useValue: data },
        { provide: DialogRef, useValue: { close: () => this.closePane() } },
        { provide: IN_PANE, useValue: true },
      ],
    });
  });

  constructor() {
    // A new filter starts again from the first page, and the open row may no longer be in it.
    effect(() => {
      const f = this.filter();
      untracked(() => {
        this.svc.load(f);
        if (this.inspector() === 'adaptive') this.close(false);
      });
    });
    // Crossing the pane's width keeps the open row open: the pane becomes a popup and the popup the pane.
    effect(() => {
      const pane = this.pane();
      untracked(() => {
        const open = this.selected();
        if (!open || this.inspector() !== 'adaptive') return;
        // Saves made in the old presentation are in the list, not in the row that was opened; the new one starts
        // from them so its note box does not show, and then overwrite, an older note.
        const row = this.svc.latest(open);
        this.moved.set(undefined);
        this.selected.set(row);
        if (pane) {
          this.dropDialog();
          afterNextRender(() => this.focusPane(), { injector: this.injector });
        } else this.openDialog(row);
      });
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

  protected dot(t: Transaction): string | null {
    return t.category_key && !this.cats.leavesOut(t.category_key)
      ? categoryColour(t.category_key).colour
      : null;
  }

  protected markText = markText;
  protected flagPill = FLAG_PILL;
  protected initials = initials;
  protected hue = hueOf;

  // The rows shown are asked for again, as many as there are, so a change does not drop the ones added by Show more.
  protected reload(quiet = false) {
    this.svc.load(this.filter(), quiet, Math.max(DEFAULT_PAGE_SIZE, this.svc.items().length));
  }

  protected more() {
    this.svc.loadMore(this.filter());
  }

  protected open(t: Transaction) {
    const pane = this.inspector() === 'adaptive' && this.pane();
    // The row already shown in the pane: rebuilding it would lose a refused save waiting for Retry.
    if (pane && this.selected()?.id === t.id && this.trail().length === 0) {
      afterNextRender(() => this.focusPane(), { injector: this.injector });
      return;
    }
    this.dropDialog();
    this.trail.set([]);
    this.moved.set(undefined);
    this.openedFrom.set(t.id);
    this.selected.set(t);
    if (pane) {
      // Focus moves into the pane so the keyboard reaches it without tabbing through the list.
      afterNextRender(() => this.focusPane(), { injector: this.injector });
    } else {
      this.openDialog(t);
    }
  }

  // A related payment replaces the details in place; nothing about the list, its filters or its page changes. The
  // row is taken as last saved, since a payment outside the dates shown is not in the list.
  private follow(next: Transaction) {
    const here = this.selected();
    if (!here) return;
    this.trail.update((t) => [...t, here]);
    this.moved.set({ how: 'forward' });
    this.selected.set(this.svc.latest(next));
  }

  private back() {
    const here = this.selected();
    const before = this.trail().at(-1);
    if (!here || !before) return;
    this.trail.update((t) => t.slice(0, -1));
    this.moved.set({ how: 'back', from: here.id });
    this.selected.set(this.svc.latest(before));
  }

  private openDialog(t: Transaction) {
    const ref = this.dialog.open<void>(TxDetailHost, {
      data: { detail: this.detail },
      injector: this.injector,
      ...FRAME_CONFIG,
      // Found when the dialog closes, not now: the list may have been drawn again behind it, and the button
      // that opened it is then a new element.
      restoreFocus: `[data-open="${this.openedFrom() ?? t.id}"]`,
    });
    this.ref = ref;
    ref.closed.subscribe(() => {
      // A popup closed to give way to the pane is not the user shutting the row.
      if (this.ref !== ref) return;
      this.ref = null;
      this.selected.set(null);
      this.trail.set([]);
    });
  }

  // Closes the popup without forgetting the open row.
  private dropDialog() {
    const ref = this.ref;
    this.ref = null;
    ref?.close();
  }

  // Shuts whatever shows the open row; `focusRow` puts the keyboard back where it came from.
  private close(focusRow: boolean) {
    const from = this.openedFrom();
    this.selected.set(null);
    this.trail.set([]);
    this.dropDialog();
    if (focusRow && from !== null) this.focusRow(from);
  }

  protected closePane() {
    this.close(true);
  }

  // Escape closes the pane, unless it is closing an open dropdown.
  protected paneEscape(e: Event) {
    const target = e.target as Element | null;
    if (e.defaultPrevented || target?.closest('.sel-list, [aria-expanded="true"]')) return;
    this.closePane();
  }

  private focusRow(id: number) {
    afterNextRender(
      // The row may have left the list since (a filter it no longer fits): the first row is the nearest place.
      () =>
        (
          this.host.nativeElement.querySelector<HTMLElement>(`[data-open="${id}"]`) ??
          this.host.nativeElement.querySelector<HTMLElement>('.row[data-open]')
        )?.focus(),
      { injector: this.injector },
    );
  }

  private focusPane() {
    const heading = this.host.nativeElement.querySelector<HTMLElement>('.pane h2');
    if (!heading) return;
    heading.tabIndex = -1;
    heading.focus();
  }
}
