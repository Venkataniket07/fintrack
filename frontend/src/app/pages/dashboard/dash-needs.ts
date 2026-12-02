import { ChangeDetectionStrategy, Component, computed, inject, input, output } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Account } from '../../models/account';
import { ReportSummary } from '../../models/report';
import { formatInr } from '../../shared/inr';
import { parts } from '../../shared/period';
import { Icon, IconName } from '../../shared/icon';
import { WaitingService } from '../../waiting.service';
import { shortRange } from './dash-dates';

interface Need {
  id: string;
  icon: IconName;
  strong: string;
  rest: string;
  scope?: string; // where its count comes from, when that is not the range and account on show
  action: string;
  link?: { path: string; query?: Record<string, string> };
}

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

// What waits for the user, one row each with a count and the one thing to do about it; a row is there only while its
// count is above zero. Untagged spends, suggested transfers and missing statements are of the range and account on
// show. The recurring payments and payee pairs are the shell's counts, for every account and date, and say so.
@Component({
  selector: 'app-dash-needs',
  imports: [Icon, RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './dash-needs.scss',
  templateUrl: './dash-needs.html',
})
export class DashNeeds {
  readonly summary = input.required<ReportSummary>();
  readonly accounts = input<Account[]>([]);
  readonly rangeLabel = input('');
  readonly accountName = input<string | null>(null);
  readonly openUntagged = output<void>();
  readonly importStatement = output<void>();

  private readonly counts = inject(WaitingService).counts;

  protected readonly needs = computed<Need[]>(() => {
    const s = this.summary();
    const out: Need[] = [];

    // A suggested transfer without a category is a line of its own, so it is not counted here as well.
    const none = s.expense.lines.find((l) => l.key === null);
    const rows = none ? none.count - none.pending_count : 0;
    if (rows > 0) {
      out.push({
        id: 'untagged',
        icon: 'flag',
        strong: plural(rows, 'spend', 'spends'),
        rest: `${rows === 1 ? 'is' : 'are'} untagged (${formatInr(none!.amount_paise - none!.pending_paise)})`,
        action: 'Set categories',
      });
    }

    const c = this.counts();
    if (s.pending.count > 0) {
      out.push({
        id: 'transfers',
        icon: 'transfers',
        strong: plural(s.pending.count, 'suggested transfer', 'suggested transfers'),
        rest: `(${formatInr(s.pending.amount_paise)}) ${s.pending.count === 1 ? 'is' : 'are'} in your totals until you decide`,
        scope: c.transfers > s.pending.count ? `${c.transfers} in all accounts and dates` : undefined,
        action: 'Review',
        link: { path: '/transfers', query: { status: 'suggested' } },
      });
    }

    if (c.recurring > 0) {
      out.push({
        id: 'recurring',
        icon: 'recurring',
        strong: plural(c.recurring, 'recurring payment', 'recurring payments'),
        rest: 'to confirm',
        scope: 'all accounts and dates',
        action: 'Review',
        link: { path: '/recurring' },
      });
    }
    if (c.people > 0) {
      out.push({
        id: 'people',
        icon: 'people',
        strong: plural(c.people, 'pair of payees', 'pairs of payees'),
        rest: `may be the same ${c.people === 1 ? 'person' : 'people'}`,
        scope: 'all accounts and dates',
        action: 'Review',
        link: { path: '/people' },
      });
    }

    // The card bill is a spend until it is linked to the card's own account; with the card imported too, the same
    // money can be counted twice.
    const bill = s.expense.lines.find((l) => l.key === 'credit_card_payment');
    if (bill && this.accounts().some((a) => a.kind === 'credit_card')) {
      out.push({
        id: 'card',
        icon: 'transfers',
        strong: 'Credit card bills',
        rest: `(${formatInr(bill.amount_paise)}) count as spends. If the card statement is imported too, link the payment to the card so it is not counted twice`,
        action: 'Review',
        link: { path: '/transfers' },
      });
    }

    const gaps = s.coverage.filter((a) => a.missing.length > 0);
    if (gaps.length === 1) {
      const year = parts(s.date_to)[0];
      const [first, ...others] = gaps[0].missing;
      out.push({
        id: 'gaps',
        icon: 'calendar',
        strong: `${gaps[0].account_name}:`,
        rest: `no statement for ${shortRange(first, year)}${others.length ? ` and ${others.length} more` : ''}`,
        action: 'Import',
      });
    } else if (gaps.length > 1) {
      out.push({
        id: 'gaps',
        icon: 'calendar',
        strong: `${gaps.length} accounts`,
        rest: 'have days with no statement',
        action: 'Import',
      });
    }
    return out;
  });

  // The all-clear says what it was checked against: the range and account on show, and the counts that are not.
  protected readonly clear = computed(
    () =>
      `All clear for ${this.rangeLabel()}${this.accountName() ? ` in ${this.accountName()}` : ''}: no untagged spends, ` +
      'suggested transfers or missing statements. Nothing waits in Recurring or Payees, which are counted across all accounts and dates.',
  );

  protected act(n: Need) {
    if (n.id === 'untagged') this.openUntagged.emit();
    else if (n.id === 'gaps') this.importStatement.emit();
  }
}
