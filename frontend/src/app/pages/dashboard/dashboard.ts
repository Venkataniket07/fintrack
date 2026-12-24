import { Dialog } from '@angular/cdk/dialog';
import { ChangeDetectionStrategy, Component, ElementRef, OnInit, computed, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import { AccountsService } from '../../accounts.service';
import { ExcludedLine } from '../../models/report';
import { ReportService } from '../../report.service';
import { formatIsoDate } from '../../shared/date';
import { DateRange } from '../../shared/date-range/date-range';
import { EmptyState } from '../../shared/empty-state';
import { InfoButton } from '../../shared/info';
import { formatInr } from '../../shared/inr';
import { Period, parts, thisMonth, todayIso, toIso } from '../../shared/period';
import { UNCATEGORISED } from '../../transactions.service';
import { rangeLabel } from '../../shared/range';
import { DashCategories, OpenLine } from './dash-categories';
import { DashCoverage } from './dash-coverage';
import { DashHero } from './dash-hero';
import { DashKpis, Kind } from './dash-kpis';
import { DashLeftOut } from './dash-left-out';
import { DashNeeds } from './dash-needs';
import { Comparison, compare, previousLabel, previousPeriod, trendWindow } from './dash-math';
import { DashTrend, OpenMonth } from './dash-trend';
import { Dropdown } from '../../shared/dropdown';
import { excludedLineFilter } from './line-filter';
import { LineRows, LineRowsData } from './line-rows';
import { ImportLauncher } from '../../shared/open-import';
import { LoadFailure } from '../../shared/load-failure';

// The whole month a date is in.
function monthOf(iso: string): Period {
  const [y, m] = parts(iso);
  return { from: toIso(y, m, 1), to: toIso(y, m, new Date(Date.UTC(y, m, 0)).getUTCDate()) };
}

// The range, as figures that choose what the cards below show: where the money went by category, by month, what the
// totals leave out or are waiting for, and which statements are imported. One range and one chosen figure drive
// every card. A line opens the rows behind it; a change made there reads the totals again when the dialog closes.
@Component({
  selector: 'app-dashboard',
  imports: [
    LoadFailure,
    DashCategories,
    DashCoverage,
    DashHero,
    DashKpis,
    DashLeftOut,
    DashNeeds,
    DashTrend,
    DateRange,
    Dropdown,
    EmptyState,
    InfoButton,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './dashboard.scss',
  templateUrl: './dashboard.html',
})
export class Dashboard implements OnInit {
  protected readonly svc = inject(ReportService);
  protected readonly importer = inject(ImportLauncher);
  protected readonly accounts = inject(AccountsService);
  private readonly dialog = inject(Dialog);
  private readonly router = inject(Router);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);

  protected readonly today = todayIso();
  protected readonly from = signal('');
  protected readonly to = signal('');
  protected readonly kind = signal<Kind>('spend');
  // The one account the figures are narrowed to; null is all of them.
  protected readonly account = signal<number | null>(null);
  protected readonly accountName = computed(
    () => this.accounts.accounts().find((a) => a.id === this.account())?.name ?? null,
  );

  protected readonly range = computed(() => rangeLabel(this.from(), this.to(), this.today));
  protected readonly earlier = computed(() => previousLabel(this.from(), this.to(), this.today));

  // How the earlier period compares: not at all while it loads, as unavailable when it could not be read, and otherwise
  // as like for like or with the reason it is not.
  protected readonly comparison = computed<Comparison | null>(() => {
    const s = this.svc.summary();
    if (!s) return null;
    if (this.svc.previousState() === 'error') {
      return { kind: 'unavailable', note: `${this.earlier()} could not be loaded, so there is nothing to compare with` };
    }
    return compare(s, this.svc.previous(), this.earlier());
  });

  // The statement cards fold on a narrow screen; "See statements" under the figure opens the one that explains it.
  protected readonly coverageOpen = signal(false);
  protected readonly leftOutOpen = signal(false);

  // After a reload failed with figures still on screen: they are older than the page looks, so say from when and for
  // what, with the same filters they were read with.
  protected readonly stale = computed(() => {
    const l = this.svc.loaded();
    if (!l || !(this.svc.refreshFailed() || this.svc.monthsRefreshFailed())) return '';
    const name = l.account === null ? 'all accounts' : (this.accounts.accounts().find((a) => a.id === l.account)?.name ?? 'one account');
    return `Could not refresh. These figures were loaded at ${l.at} for ${rangeLabel(l.from, l.to, this.today)}, ${name}.`;
  });

  // A range with statements but nothing recorded in it: say where the last statement ends and offer that month.
  protected readonly quiet = computed(() => {
    const s = this.svc.summary();
    if (!s || !s.has_imports) return null;
    const empty =
      s.expense.lines.length + s.income.lines.length + s.investment.invested.lines.length === 0 &&
      s.excluded.count === 0 &&
      s.investment.redeemed.count === 0;
    if (!empty) return null;
    const last = s.coverage.map((a) => a.last_covered).filter((d): d is string => d !== null).sort().pop() ?? null;
    const month = last ? monthOf(last) : null;
    return {
      last,
      lastLabel: last ? formatIsoDate(last) : '',
      lastMonth: month,
      monthLabel: month ? rangeLabel(month.from, month.to, this.today) : '',
    };
  });

  ngOnInit() {
    this.accounts.load();
    this.pick(thisMonth(this.today));
  }

  protected pick(p: Period) {
    this.from.set(p.from);
    this.to.set(p.to);
    this.apply();
  }

  // Everything on the page follows the range: the totals, the period before for the changes, and the months.
  private apply(quiet = false) {
    const from = this.from();
    const to = this.to();
    this.svc.load(from, to, quiet, this.account());
    // Changing rows can reach the period before too ("apply to similar rows" spans every date).
    const before = previousPeriod(from, to);
    this.svc.loadPrevious(before.from, before.to, this.account(), quiet);
    this.loadMonths(quiet);
  }

  private loadMonths(quiet = false) {
    const w = trendWindow(this.from(), this.to());
    this.svc.loadMonths(w.within, w.before, quiet, this.account());
  }

  protected pickAccount(e: Event) {
    const value = (e.target as HTMLSelectElement).value;
    this.account.set(value === '' ? null : Number(value));
    this.apply();
  }

  protected retry() {
    this.apply();
  }

  // Read again in place, keeping what is on screen, when a refresh failed.
  protected refresh() {
    this.apply(true);
  }

  protected showMonth(p: Period) {
    this.pick(p);
  }

  protected seeStatements() {
    this.coverageOpen.set(true);
    requestAnimationFrame(() =>
      this.host.nativeElement.querySelector('#statements')?.scrollIntoView?.({ block: 'start', behavior: 'smooth' }),
    );
  }

  protected retryMonths() {
    this.loadMonths();
  }

  // A line opens Transactions on the same range, narrowed to its kind and category, which lists the rows its figure
  // adds up; a payee is found by its name among the investments.
  protected openLine(o: OpenLine) {
    if (o.kind === 'invest') {
      this.showRows('invest', { q: o.line.label === 'No payee' ? null : o.line.label });
    } else {
      this.showRows(o.kind, { category: o.line.key ?? UNCATEGORISED });
    }
  }

  // A month of the history chart opens Transactions on the days it holds, narrowed to the figure on show.
  protected openMonth(m: OpenMonth) {
    void this.router.navigate(['/transactions'], { queryParams: this.withAccount({ from: m.from, to: m.to, kind: m.kind }) });
  }

  // Suggested transfers are decided on the Transfers page.
  protected openWaiting() {
    void this.router.navigate(['/transfers']);
  }

  protected openUntagged() {
    this.showRows('spend', { category: UNCATEGORISED });
  }

  private showRows(kind: Kind, more: { category?: string; q?: string | null }) {
    const s = this.svc.summary();
    if (!s) return;
    const queryParams: Record<string, string> = { from: s.date_from, to: s.date_to, kind };
    for (const [k, v] of Object.entries(more)) if (v) queryParams[k] = v;
    void this.router.navigate(['/transactions'], { queryParams: this.withAccount(queryParams) });
  }

  // Rows opened from the Dashboard are of the account it is narrowed to.
  private withAccount(params: Record<string, string>): Record<string, string> {
    const id = this.account();
    return id === null ? params : { ...params, account: String(id) };
  }

  protected openExcluded(l: ExcludedLine) {
    const s = this.svc.summary();
    if (!s) return;
    this.openRows(
      {
        title: l.label,
        figures: `${this.rows(l.count)} · debit ${formatInr(l.debit_paise)} · credit ${formatInr(l.credit_paise)}`,
        filter: { ...excludedLineFilter(l, s.date_from, s.date_to), account_id: this.account() },
      },
      s.date_from,
      s.date_to,
    );
  }

  private openRows(data: Pick<LineRowsData, 'title' | 'figures' | 'note' | 'filter'>, from: string, to: string) {
    let changed = false;
    const ref = this.dialog.open(LineRows, {
      data: {
        ...data,
        period: `${formatIsoDate(from)} to ${formatIsoDate(to)}`,
        changed: () => (changed = true),
      } satisfies LineRowsData,
      panelClass: 'ft-dialog',
      backdropClass: 'ft-dialog-backdrop',
      ariaLabelledBy: 'line-rows-title',
      restoreFocus: true,
    });
    // A category, person or link change can move the totals: read them again, in place.
    ref.closed.subscribe(() => {
      if (changed) this.apply(true);
    });
  }

  private rows(n: number): string {
    return `${n} ${n === 1 ? 'row' : 'rows'}`;
  }
}
