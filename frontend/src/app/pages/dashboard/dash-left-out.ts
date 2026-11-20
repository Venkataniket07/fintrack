import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ExcludedLine, ReportSummary } from '../../models/report';
import { Badge } from '../../shared/badge';
import { formatInr } from '../../shared/inr';

interface Item {
  label: string;
  amount: number;
  note: string;
  waiting: boolean;
  line: ExcludedLine | null; // the rows behind it, when it has some
}

const rows = (n: number) => `${n} ${n === 1 ? 'row' : 'rows'}`;

// What the totals leave out, and what waits for the user's say-so: transfers between their own accounts, suggested
// transfers (still counted until decided), spends with no category, any category marked as not spending, and rows whose
// category is no longer in the category file (in no total until the user picks another).
@Component({
  selector: 'app-dash-left-out',
  imports: [Badge, RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './dash-left-out.scss',
  templateUrl: './dash-left-out.html',
})
export class DashLeftOut {
  readonly summary = input.required<ReportSummary>();
  readonly openExcluded = output<ExcludedLine>();
  readonly openUntagged = output<void>();

  protected readonly money = formatInr;

  protected readonly pending = computed(() => this.summary().pending);
  // A suggested transfer without a category is listed on its own line, so it is not counted here as well.
  protected readonly untagged = computed(() => {
    const l = this.summary().expense.lines.find((x) => x.key === null);
    return l
      ? { count: l.count - l.pending_count, amount_paise: l.amount_paise - l.pending_paise }
      : { count: 0, amount_paise: 0 };
  });

  protected readonly items = computed<Item[]>(() => {
    const s = this.summary();
    const moved = s.excluded.lines.find((l) => l.reason === 'confirmed_transfer');
    const p = s.pending;
    const u = this.untagged();
    const out: Item[] = [
      {
        label: 'Moved between your own accounts',
        amount: moved ? Math.max(moved.debit_paise, moved.credit_paise) : 0,
        note: moved
          ? `${moved.count} confirmed transfer ${moved.count === 1 ? 'row' : 'rows'}. Left out of spends and income.`
          : 'None confirmed in this range.',
        waiting: false,
        line: moved ?? null,
      },
      {
        label: 'Possible transfers',
        amount: p.amount_paise,
        note: p.count
          ? `${p.count} suggested ${p.count === 1 ? 'transfer' : 'transfers'}. Counted in spends and income until you decide.`
          : 'Nothing waiting in this range.',
        waiting: true,
        line: null,
      },
      {
        label: 'Untagged spends',
        amount: u.amount_paise,
        note: u.count ? `${rows(u.count)}. In spends, but not in any category total.` : 'Every spend has a category.',
        waiting: true,
        line: null,
      },
    ];
    for (const l of s.excluded.lines.filter((x) => x.reason === 'category')) {
      const both = l.debit_paise > 0 && l.credit_paise > 0;
      out.push({
        label: l.label,
        amount: Math.max(l.debit_paise, l.credit_paise),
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
        note: `${rows(back.count)}. Not counted as income.`,
        waiting: false,
        line: null,
      });
    }
    return out;
  });
}
