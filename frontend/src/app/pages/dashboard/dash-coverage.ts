import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { Account } from '../../models/account';
import { MissingRange, ReportSummary } from '../../models/report';
import { parts } from '../../shared/period';
import { coverageBars } from './dash-math';

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

// How many gaps one account names in the sentence before "and n more".
const NAMED = 2;

// The product's own picture: for each account, the days of the range it has a statement for. Totals are only as
// complete as the statements, so the days with none are named under the bars.
@Component({
  selector: 'app-dash-coverage',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './dash-coverage.scss',
  templateUrl: './dash-coverage.html',
})
export class DashCoverage {
  readonly summary = input.required<ReportSummary>();
  readonly accounts = input<Account[]>([]);
  readonly rangeLabel = input('');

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

  // "No statement: Test Current 20–26 Oct", or that every day is covered.
  protected readonly finding = computed(() => {
    const named = this.rows()
      .filter((r) => r.missing.length > 0)
      .map((r) => {
        const shown = r.missing.slice(0, NAMED).map((m) => this.short(m));
        const rest = r.missing.length - NAMED;
        return `${r.name} ${shown.join(', ')}${rest > 0 ? ` and ${rest} more` : ''}`;
      });
    return named.length ? { gaps: named.join(' · ') } : null;
  });

  // "10 Oct", "20–26 Oct", "28 Sep – 3 Oct"; the year only when it is not the range's own.
  private short(m: MissingRange): string {
    const year = parts(this.summary().date_to)[0];
    const [fy, fm, fd] = parts(m.date_from);
    const [ty, tm, td] = parts(m.date_to);
    const y = (n: number) => (n === year ? '' : ` ${n}`);
    if (m.date_from === m.date_to) return `${fd} ${MONTHS[fm - 1]}${y(fy)}`;
    if (fy === ty && fm === tm) return `${fd}–${td} ${MONTHS[tm - 1]}${y(ty)}`;
    return `${fd} ${MONTHS[fm - 1]}${y(fy)} – ${td} ${MONTHS[tm - 1]}${y(ty)}`;
  }
}
