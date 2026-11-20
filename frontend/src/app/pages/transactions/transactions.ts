import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  Injector,
  afterNextRender,
  computed,
  effect,
  inject,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { ActivatedRoute, ParamMap, Router } from '@angular/router';
import { Subscription, distinctUntilChanged, map } from 'rxjs';
import { AccountsService } from '../../accounts.service';
import { CategoriesService } from '../../categories.service';
import { KindFilter, TransactionFilter } from '../../models/transaction';
import { DateRange } from '../../shared/date-range/date-range';
import { Dropdown } from '../../shared/dropdown';
import { Icon } from '../../shared/icon';
import { InfoButton } from '../../shared/info';
import { Period, problemOf, todayIso } from '../../shared/period';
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

interface Linked {
  from: string | null;
  to: string | null;
  kind: string | null;
  category: string | null;
  account: string | null;
}

function linkedOf(p: ParamMap): Linked {
  return {
    from: p.get('from'),
    to: p.get('to'),
    kind: p.get('kind'),
    category: p.get('category'),
    account: p.get('account'),
  };
}

// The rows of every account, newest first, under a heading for each day. The range, the chips, the account and
// the category are chosen here and sent to the API by the shared list, which also holds the paging and opens a
// row's full details (narration, balance, category, person, note, transfer) in a dialog.
@Component({
  selector: 'app-transactions',
  imports: [DateRange, Dropdown, Icon, InfoButton, TxList],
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
  private readonly injector = inject(Injector);
  private readonly pill = viewChild<ElementRef<HTMLButtonElement>>('pillRemove');
  private readonly categoryList = viewChild<ElementRef<HTMLSelectElement>>('categoryList');
  private pause: ReturnType<typeof setTimeout> | undefined;
  private counting: Subscription | null = null;
  private readonly route = inject(ActivatedRoute);
  // The words the top bar's search put in the address; the address is where they live.
  private readonly searched = toSignal(
    this.route.queryParamMap.pipe(map((p) => (p.get('q') ?? '').trim())),
    {
      initialValue: '',
    },
  );
  // The filters a link from another page chose (the Dashboard sends the range, kind, category and account of a line). Only a
  // change in these five reads the address again, so typing a search never puts back a chip the user has moved.
  private readonly linked = toSignal(
    this.route.queryParamMap.pipe(
      map(linkedOf),
      distinctUntilChanged(
        (a, b) =>
          a.from === b.from &&
          a.to === b.to &&
          a.kind === b.kind &&
          a.category === b.category &&
          a.account === b.account,
      ),
    ),
    { initialValue: linkedOf(this.route.snapshot.queryParamMap) },
  );

  protected readonly today = todayIso();
  // The page opens already on what the address chose, so the first rows asked for are the right ones. With nothing
  // chosen there is no range: every row is shown.
  protected readonly filter = signal<TransactionFilter>({
    ...NO_FILTER,
    ...this.chosen(linkedOf(this.route.snapshot.queryParamMap)),
  });
  protected readonly uncategorised = UNCATEGORISED;
  // The category chosen, in words, for its pill.
  protected readonly categoryName = computed(() => {
    const key = this.filter().category;
    return key === UNCATEGORISED
      ? 'Untagged'
      : (this.cats.categories().find((c) => c.key === key)?.label ?? key);
  });
  protected readonly chips = CHIPS;
  // How many rows in the range (or in all of them, with no range) still need a look; null until the first answer.
  protected readonly reviewCount = signal<number | null>(null);
  // Anything chosen, the range included: what Clear filters takes away.
  protected readonly active = computed(() => {
    const f = this.filter();
    return (
      f.account_id !== null ||
      f.category !== '' ||
      f.kind !== '' ||
      !!f.q ||
      f.date_from !== '' ||
      f.date_to !== ''
    );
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
    effect(() => {
      const l = this.linked();
      untracked(() => this.take(l));
    });
    inject(DestroyRef).onDestroy(() => clearTimeout(this.pause));
  }

  // What the address chose, less anything that makes no sense: a range must be whole, no more than a year and not
  // after today, and a kind must be one of the chips. A category is left to the API, which finds no rows for a key
  // it does not know.
  private chosen(l: Linked): Partial<TransactionFilter> {
    const patch: Partial<TransactionFilter> = {};
    if (l.from && l.to && problemOf(l.from, l.to) === null && l.to <= this.today) {
      patch.date_from = l.from;
      patch.date_to = l.to;
    }
    if (l.kind !== null && CHIPS.some((c) => c.value === l.kind && c.value !== ''))
      patch.kind = l.kind as KindFilter;
    if (l.category) patch.category = l.category;
    if (l.account && /^\d+$/.test(l.account)) patch.account_id = Number(l.account);
    return patch;
  }

  // Nothing is asked again for what the page already shows.
  private take(l: Linked) {
    const patch = this.chosen(l);
    const now = this.filter();
    if (Object.entries(patch).some(([k, v]) => now[k as keyof TransactionFilter] !== v))
      this.set(patch);
  }

  // A filter the page changes itself is written to the address, so a reload shows what is on screen; a value that is
  // the default (All, All categories) is taken out instead.
  private write(params: Record<string, string | null>) {
    const here = this.route.snapshot.queryParamMap;
    if (Object.entries(params).every(([k, v]) => here.get(k) === v)) return;
    void this.router.navigate([], {
      queryParams: params,
      queryParamsHandling: 'merge',
      replaceUrl: true,
    });
  }

  private rangeOf(p: Period) {
    return { date_from: p.from, date_to: p.to };
  }

  // A newer count cancels an older one still out, so a slow answer for a filter that was left cannot replace the count.
  protected countReview(f = this.reviewFilter()) {
    this.counting?.unsubscribe();
    this.counting = this.counts
      .count(f)
      .subscribe({ next: (n) => this.reviewCount.set(n), error: () => undefined });
  }

  // A filter change starts again from the first page (the list does that when its filter changes).
  protected set(patch: Partial<TransactionFilter>) {
    this.filter.update((f) => ({ ...f, ...patch }));
  }

  protected pickRange(p: Period) {
    this.set(this.rangeOf(p));
    this.write({ from: p.from || null, to: p.to || null });
  }

  protected pickKind(kind: KindFilter) {
    this.set({ kind });
    this.write({ kind: kind || null });
  }

  protected clear() {
    this.filter.set({ ...NO_FILTER });
    this.write({ q: null, kind: null, category: null, account: null, from: null, to: null });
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
    this.write({ account: value || null });
  }

  protected pickCategory(e: Event) {
    const category = (e.target as HTMLSelectElement).value;
    this.set({ category });
    this.write({ category: category || null });
    // The list gives way to the pill, so focus goes to the pill's button rather than to nothing.
    if (category)
      afterNextRender(() => this.pill()?.nativeElement.focus(), { injector: this.injector });
  }

  protected removeCategory() {
    this.set({ category: '' });
    this.write({ category: null });
    afterNextRender(() => this.categoryList()?.nativeElement.focus(), { injector: this.injector });
  }
}
