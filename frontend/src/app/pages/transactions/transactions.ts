import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  computed,
  effect,
  inject,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Router } from '@angular/router';
import { map } from 'rxjs';
import { AccountsService } from '../../accounts.service';
import { CategoriesService } from '../../categories.service';
import { KindFilter, TransactionFilter } from '../../models/transaction';
import { DateRange } from '../../shared/date-range/date-range';
import { InfoButton } from '../../shared/info';
import { Period, thisMonth, todayIso } from '../../shared/period';
import { TxList } from '../../shared/tx-list/tx-list';
import { NO_FILTER, TransactionsService, UNCATEGORISED } from '../../transactions.service';

// What the chips offer, in words. The rows each keeps are the API's `kind`: the same rules the totals use.
const CHIPS: readonly { value: KindFilter; label: string }[] = [
  { value: '', label: 'All' },
  { value: 'spend', label: 'Spends' },
  { value: 'income', label: 'Income' },
  { value: 'invest', label: 'Investments' },
  { value: 'transfer', label: 'Transfers' },
  { value: 'review', label: 'Review' },
];

const SEARCH_PAUSE_MS = 300;

// The rows of every account, newest first, under a heading for each day. The range, the chips, the account and
// the category are chosen here and sent to the API by the shared list, which also holds the paging and opens a
// row's full details (narration, balance, category, person, note, transfer) in a dialog.
@Component({
  selector: 'app-transactions',
  imports: [DateRange, InfoButton, TxList],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './transactions.scss',
  templateUrl: './transactions.html',
})
export class Transactions {
  protected readonly accounts = inject(AccountsService);
  protected readonly cats = inject(CategoriesService);
  private readonly counts = inject(TransactionsService);
  private readonly router = inject(Router);
  private readonly search = viewChild.required<ElementRef<HTMLInputElement>>('search');
  private pause: ReturnType<typeof setTimeout> | undefined;
  // The words the top bar's search put in the address; the address is where they live.
  private readonly searched = toSignal(
    inject(ActivatedRoute).queryParamMap.pipe(map((p) => (p.get('q') ?? '').trim())),
    { initialValue: '' },
  );

  protected readonly today = todayIso();
  private readonly month = this.rangeOf(thisMonth(this.today));
  protected readonly filter = signal<TransactionFilter>({ ...NO_FILTER, ...this.month });
  protected readonly uncategorised = UNCATEGORISED;
  protected readonly chips = CHIPS;
  // How many rows in the range still need a look; null until the first answer.
  protected readonly reviewCount = signal<number | null>(null);
  // Anything chosen apart from the range: what Clear filters takes away.
  protected readonly active = computed(() => {
    const f = this.filter();
    return f.account_id !== null || f.category !== '' || f.kind !== '' || !!f.q;
  });
  // The review count follows the range and the account, not the chip or the category.
  private readonly reviewFilter = computed<TransactionFilter>(
    () => {
      const f = this.filter();
      return {
        ...NO_FILTER,
        account_id: f.account_id,
        date_from: f.date_from,
        date_to: f.date_to,
        kind: 'review',
      };
    },
    {
      equal: (a, b) =>
        a.account_id === b.account_id && a.date_from === b.date_from && a.date_to === b.date_to,
    },
  );

  constructor() {
    effect(() => {
      const f = this.reviewFilter();
      untracked(() => this.countReview(f));
    });
    effect(() => {
      const q = this.searched();
      untracked(() => {
        if ((this.filter().q ?? '') !== q) this.set({ q });
        // Words typed here come back through the address; the box is only rewritten for words from elsewhere
        // (the top bar, Clear filters), never while the user is typing in it.
        const box = this.search().nativeElement;
        if (box.value.trim() !== q && document.activeElement !== box) box.value = q;
      });
    });
    inject(DestroyRef).onDestroy(() => clearTimeout(this.pause));
  }

  private rangeOf(p: Period) {
    return { date_from: p.from, date_to: p.to };
  }

  protected countReview(f = this.reviewFilter()) {
    this.counts
      .count(f)
      .subscribe({ next: (n) => this.reviewCount.set(n), error: () => undefined });
  }

  // A filter change starts again from the first page (the list does that when its filter changes).
  protected set(patch: Partial<TransactionFilter>) {
    this.filter.update((f) => ({ ...f, ...patch }));
  }

  protected pickRange(p: Period) {
    this.set(this.rangeOf(p));
  }

  protected pickKind(kind: KindFilter) {
    this.set({ kind });
  }

  protected clear() {
    this.filter.update((f) => ({ ...NO_FILTER, date_from: f.date_from, date_to: f.date_to }));
    if (this.searched()) {
      void this.router.navigate([], { queryParams: { q: null }, queryParamsHandling: 'merge' });
    }
  }

  // The words live in the address, as when the top bar sends them, so there is one place they are read from.
  // Rows are asked for once the typing pauses, or at once on Enter.
  protected typed(words: string) {
    clearTimeout(this.pause);
    this.pause = setTimeout(() => this.searchNow(words), SEARCH_PAUSE_MS);
  }

  protected searchNow(words: string) {
    clearTimeout(this.pause);
    const q = words.trim();
    if (q === this.searched()) return;
    void this.router.navigate([], {
      queryParams: { q: q || null },
      queryParamsHandling: 'merge',
      replaceUrl: true,
    });
  }

  protected pickAccount(e: Event) {
    const value = (e.target as HTMLSelectElement).value;
    this.set({ account_id: value === '' ? null : Number(value) });
  }

  protected pickCategory(e: Event) {
    this.set({ category: (e.target as HTMLSelectElement).value });
  }
}
