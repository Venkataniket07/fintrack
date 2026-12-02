import { ChangeDetectionStrategy, Component, computed, input, model } from '@angular/core';
import { Account } from '../../models/account';
import { ReportSummary } from '../../models/report';
import { Icon } from '../../shared/icon';
import { gapNames } from './dash-dates';
import { coverageBars } from './dash-math';

// The product's own picture: for each account, the days of the range it has a statement for. Totals are only as
// complete as the statements, so the days with none are named under the bars.
@Component({
  selector: 'app-dash-coverage',
  imports: [Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './dash-coverage.scss',
  templateUrl: './dash-coverage.html',
})
export class DashCoverage {
  readonly summary = input.required<ReportSummary>();
  readonly accounts = input<Account[]>([]);
  readonly rangeLabel = input('');
  // On a narrow card the details are folded under one line; a wide card always shows them.
  readonly open = model(false);

  protected readonly rows = computed(() => {
    const s = this.summary();
    return s.coverage.map((c) => {
      const bars = coverageBars(s.date_from, s.date_to, c.missing);
      const acc = this.accounts().find((a) => a.id === c.account_id);
      const last4 = /(\d{4})$/.exec(acc?.account_no_masked ?? '')?.[1];
      const detail = [acc?.bank, last4 ? `••${last4}` : null].filter(Boolean).join(' ');
      return {
        id: c.account_id,
        name: c.account_name,
        detail,
        bars,
        days: `${bars.coveredDays} of ${bars.totalDays} days`,
        label: `${c.account_name}: statements for ${bars.coveredDays} of ${bars.totalDays} days`,
        missing: c.missing,
      };
    });
  });

  // The accounts with no statement for some day, from the same data as the warning under the headline figure.
  protected readonly finding = computed(() => {
    const named = gapNames(this.summary());
    return named.length ? { gaps: named.join(' · ') } : null;
  });

  // The one line a folded card shows.
  protected readonly headline = computed(() => {
    const rows = this.rows();
    if (!rows.length) return 'No account has a statement to count';
    const gaps = rows.filter((r) => r.missing.length > 0).length;
    return gaps === 0
      ? `All ${rows.length} ${rows.length === 1 ? 'account' : 'accounts'} complete`
      : `${rows.length - gaps} of ${rows.length} ${rows.length === 1 ? 'account' : 'accounts'} complete · ${gaps} with gaps`;
  });
}
