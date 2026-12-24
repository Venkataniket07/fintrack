import { ChangeDetectionStrategy, Component, computed, input, model, output } from '@angular/core';
import { ExcludedLine, ReportSummary } from '../../models/report';
import { Badge } from '../../shared/badge';
import { Icon } from '../../shared/icon';
import { formatInr } from '../../shared/inr';
import { whole } from './dash-money';

interface Item {
  label: string;
  amount: number;
  held: number; // what it adds to the folded line
  note: string;
  waiting: boolean;
  line: ExcludedLine | null; // the rows behind it, when it has some
}

const rows = (n: number) => `${n} ${n === 1 ? 'row' : 'rows'}`;

// What the totals leave out: transfers between the user's own accounts, any category marked as not spending, money
// taken out of investments, and rows whose category is no longer in the category file (in no total until the user picks
// another). The suggested transfers and the spends with no category are counted, so they are under Needs you.
@Component({
  selector: 'app-dash-left-out',
  imports: [Badge, Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './dash-left-out.scss',
  templateUrl: './dash-left-out.html',
})
export class DashLeftOut {
  readonly summary = input.required<ReportSummary>();
  readonly openExcluded = output<ExcludedLine>();
  // Narrowed to one account: a transfer between two accounts then has only this account's side in the data.
  readonly filtered = input(false);
  // On a narrow card the lines are folded under one line; a wide card always shows them.
  readonly open = model(false);

  protected readonly money = formatInr;
  protected readonly whole = whole;

  protected readonly items = computed<Item[]>(() => {
    const s = this.summary();
    const moved = s.excluded.lines.find((l) => l.reason === 'confirmed_transfer');
    const out: Item[] = [
      {
        label: 'Confirmed transfers',
        amount: moved ? Math.max(moved.debit_paise, moved.credit_paise) : 0,
        // A transfer's debit and credit are the same money.
        held: moved ? Math.max(moved.debit_paise, moved.credit_paise) : 0,
        note: moved
          ? `${rows(moved.count)} of money moved between your own accounts${this.filtered() ? ', the side in this account only' : ''}. Left out of spends and income.`
          : 'None confirmed in this range.',
        waiting: false,
        line: moved ?? null,
      },
    ];
    for (const l of s.excluded.lines.filter((x) => x.reason === 'category')) {
      const both = l.debit_paise > 0 && l.credit_paise > 0;
      out.push({
        label: l.label,
        amount: Math.max(l.debit_paise, l.credit_paise),
        held: l.debit_paise + l.credit_paise,
        note: `${rows(l.count)}${both ? ` · debit ${formatInr(l.debit_paise)} · credit ${formatInr(l.credit_paise)}` : ''}. Left out of spends and income.`,
        waiting: false,
        line: l,
      });
    }
    for (const l of s.unknown_category) {
      const both = l.debit_paise > 0 && l.credit_paise > 0;
      out.push({
        label: `Unknown category: ${l.label}`,
        amount: Math.max(l.debit_paise, l.credit_paise),
        held: l.debit_paise + l.credit_paise,
        note: `${rows(l.count)}${both ? ` · debit ${formatInr(l.debit_paise)} · credit ${formatInr(l.credit_paise)}` : ''}. In no total: this category is not in the category file.`,
        waiting: true,
        line: l,
      });
    }
    const back = s.investment.redeemed;
    if (back.count > 0) {
      out.push({
        label: 'Taken out of investments',
        amount: back.total_paise,
        held: back.total_paise,
        note: `${rows(back.count)}. Not counted as income.`,
        waiting: false,
        line: null,
      });
    }
    return out;
  });

  // The one line a folded card shows: how many lines and how much they hold, debits and credits not netted.
  protected readonly headline = computed(() => {
    const its = this.items().filter((i) => i.held > 0);
    if (!its.length) return 'Nothing left out';
    return `${its.length} ${its.length === 1 ? 'line' : 'lines'} · ${whole(its.reduce((t, i) => t + i.held, 0))} not counted`;
  });
}
