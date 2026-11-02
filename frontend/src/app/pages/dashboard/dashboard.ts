import { Dialog } from '@angular/cdk/dialog';
import { ChangeDetectionStrategy, Component, OnInit, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ReportService } from '../../report.service';
import { AccountCover, ExcludedLine, ReportGroup, ReportLine } from '../../models/report';
import { IsoDatePipe, formatIsoDate } from '../../shared/date';
import { EmptyState } from '../../shared/empty-state';
import { formatInr } from '../../shared/inr';
import { Money } from '../../shared/money';
import { SectionId, excludedLineFilter, sectionLineFilter } from './line-filter';
import { LineRows, LineRowsData } from './line-rows';
import { PROBLEM_TEXT, Period, lastMonth, problemOf, thisMonth, todayIso } from '../../shared/period';
import { TotalsChart } from './totals-chart';

interface Section {
  id: SectionId;
  title: string;
  note: string;
  group: ReportGroup;
}

// The month so far, or any period up to a year: income, money put into investments and expense as a chart,
// its table and a sentence, then what the totals leave out, what is pending, and the category breakdown.
// A line of the breakdown, or of what is left out, opens the rows behind it; a change made there reloads the
// totals when the dialog closes.
@Component({
  selector: 'app-dashboard',
  imports: [EmptyState, IsoDatePipe, Money, RouterLink, TotalsChart],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './dashboard.scss',
  templateUrl: './dashboard.html',
})
export class Dashboard implements OnInit {
  protected readonly svc = inject(ReportService);
  private readonly dialog = inject(Dialog);

  protected readonly from = signal('');
  protected readonly to = signal('');
  protected readonly problem = computed(() => {
    const p = problemOf(this.from(), this.to());
    return p === null ? '' : PROBLEM_TEXT[p];
  });
  private readonly today = todayIso();
  protected readonly thisMonthPeriod = thisMonth(this.today);
  protected readonly lastMonthPeriod = lastMonth(this.today);
  protected readonly isThisMonth = computed(() => this.is(this.thisMonthPeriod));
  protected readonly isLastMonth = computed(() => this.is(this.lastMonthPeriod));

  protected readonly sections = computed<Section[]>(() => {
    const s = this.svc.summary();
    if (!s) return [];
    return [
      { id: 'expense', title: 'Expense', note: 'Money spent', group: s.expense },
      { id: 'invested', title: 'Investment put in', note: 'Money sent to investments', group: s.investment.invested },
      { id: 'redeemed', title: 'Investment taken out', note: 'Money back from investments, not income', group: s.investment.redeemed },
      { id: 'income', title: 'Income', note: 'Money received, refunds included', group: s.income },
    ];
  });

  // One sentence that says what the chart shows.
  protected readonly sentence = computed(() => {
    const s = this.svc.summary();
    if (!s) return '';
    const a = (p: number) => formatInr(p);
    return (
      `From ${formatIsoDate(s.date_from)} to ${formatIsoDate(s.date_to)}: income ${a(s.income.total_paise)}, ` +
      `expense ${a(s.expense.total_paise)}, and ${a(s.investment.invested.total_paise)} put into investments ` +
      `(${a(s.investment.redeemed.total_paise)} taken out).`
    );
  });

  protected readonly nothingToShow = computed(() => {
    const s = this.svc.summary();
    return !!s && s.income.count + s.expense.count + s.investment.invested.count + s.investment.redeemed.count === 0;
  });

  ngOnInit() {
    this.pick(this.thisMonthPeriod);
  }

  private is(p: Period): boolean {
    return this.from() === p.from && this.to() === p.to;
  }

  protected pick(p: Period) {
    this.from.set(p.from);
    this.to.set(p.to);
    this.apply();
  }

  protected setFrom(value: string) {
    this.from.set(value);
    this.apply();
  }

  protected setTo(value: string) {
    this.to.set(value);
    this.apply();
  }

  // A range the API would refuse is not sent: the picker says why instead.
  private apply(quiet = false) {
    if (this.problem() === '') this.svc.load(this.from(), this.to(), quiet);
  }

  protected retry() {
    this.apply();
  }

  // The rows behind one line of a total, in a dialog. Their count equals the line's count.
  protected openLine(sec: Section, l: ReportLine, e: Event) {
    const s = this.svc.summary();
    if (!s) return;
    this.openRows(
      {
        title: l.label,
        figures: `${this.rows(l.count)} · ${formatInr(l.amount_paise)}`,
        note: sec.id === 'redeemed' ? 'Not income' : undefined,
        filter: sectionLineFilter(sec.id, l, s.date_from, s.date_to),
      },
      s.date_from,
      s.date_to,
      e,
    );
  }

  protected openExcludedLine(l: ExcludedLine, e: Event) {
    const s = this.svc.summary();
    if (!s) return;
    this.openRows(
      {
        title: l.label,
        figures: `${this.rows(l.count)} · money out ${formatInr(l.debit_paise)} · money in ${formatInr(l.credit_paise)}`,
        filter: excludedLineFilter(l, s.date_from, s.date_to),
      },
      s.date_from,
      s.date_to,
      e,
    );
  }

  private openRows(data: Pick<LineRowsData, 'title' | 'figures' | 'note' | 'filter'>, from: string, to: string, e: Event) {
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
      restoreFocus: e.currentTarget instanceof HTMLElement ? e.currentTarget : true,
    });
    // A category, person or link change can move the totals: read them again, in place.
    ref.closed.subscribe(() => {
      if (changed) this.apply(true);
    });
  }

  protected rows(n: number): string {
    return `${n} ${this.plural(n, 'row', 'rows')}`;
  }

  protected lineLabel(l: { label: string; count: number }): string {
    return `Show the ${this.rows(l.count)} of ${l.label}`;
  }

  // "28.6%" of a group, from integer paise; "—" when the group is empty.
  protected share(amount: number, total: number): string {
    return total > 0 ? `${(Math.round((amount * 1000) / total) / 10).toFixed(1)}%` : '—';
  }

  protected plural(n: number, one: string, many: string): string {
    return n === 1 ? one : many;
  }

  // What the folded "left out" section holds, in one line: the counts and amounts stay on screen.
  protected readonly leftOutSummary = computed(() => {
    const e = this.svc.summary()?.excluded;
    if (!e) return '';
    return `${this.rows(e.count)} left out · money out ${formatInr(e.debit_paise)} · money in ${formatInr(e.credit_paise)}`;
  });

  // Notes on the dates no statement covers. The days after the last statement are normal only for a period
  // still running that the statements reach into; a hole earlier on, a finished period cut short, statements
  // that end before the period starts, or an account with no statement, is the thing to look at.
  protected readonly notes = computed<{ account: string; text: string; trailing: boolean }[]>(() => {
    const s = this.svc.summary();
    if (!s) return [];
    const running = s.date_to >= this.today;
    return s.coverage.flatMap((c: AccountCover) =>
      c.missing.map((m) => {
        const range = `${formatIsoDate(m.date_from)} to ${formatIsoDate(m.date_to)}`;
        if (c.last_covered === null) {
          return { account: c.account_name, text: `No statement imported for ${range}.`, trailing: false };
        }
        const upTo = `Statements cover up to ${formatIsoDate(c.last_covered)}.`;
        if (m.date_from > c.last_covered) {
          if (running && c.last_covered >= s.date_from) return { account: c.account_name, text: upTo, trailing: true };
          return { account: c.account_name, text: `No statement covers ${range}. ${upTo}`, trailing: false };
        }
        return { account: c.account_name, text: `No statement covers ${range}.`, trailing: false };
      }),
    );
  });

  // Real gaps need a look; notes about the days after the last statement are normal while a period runs.
  protected readonly gapCount = computed(() => this.notes().filter((n) => !n.trailing).length);
  protected readonly coverageSummary = computed(() => {
    const n = this.gapCount();
    return n > 0
      ? `${n} ${n === 1 ? 'gap' : 'gaps'} to look at: totals for those dates may be low`
      : 'Statements end before the period does, which is normal while it is still running';
  });
}
