import { ChangeDetectionStrategy, Component, OnInit, computed, inject } from '@angular/core';
import { AccountsService } from '../../accounts.service';
import { Account, AccountKind, SnapshotSource } from '../../models/account';
import { IsoDatePipe } from '../../shared/date';
import { EmptyState } from '../../shared/empty-state';
import { Money } from '../../shared/money';

const KIND: Record<AccountKind, string> = {
  savings: 'Savings',
  current: 'Current',
  deposit: 'Deposit',
  cash: 'Cash',
  credit_card: 'Credit card',
};

const SOURCE: Record<SnapshotSource, string> = {
  statement_header: 'from statement header',
  statement_footer: 'from statement footer',
  manual: 'entered by you',
};

@Component({
  selector: 'app-accounts',
  imports: [EmptyState, Money, IsoDatePipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './accounts.scss',
  templateUrl: './accounts.html',
})
export class Accounts implements OnInit {
  protected readonly svc = inject(AccountsService);
  private readonly names = computed(() => new Map(this.svc.accounts().map((a) => [a.id, a.name])));

  ngOnInit() {
    this.svc.load();
  }

  protected kind(a: Account): string {
    return KIND[a.kind];
  }

  protected source(s: SnapshotSource): string {
    return SOURCE[s];
  }

  // Bank, masked number and, for a deposit, the account it sweeps from.
  protected detail(a: Account): string {
    const parent = a.parent_account_id === null ? null : this.names().get(a.parent_account_id);
    return [a.bank, a.account_no_masked, parent ? `Sweeps from ${parent}` : null]
      .filter((part) => part)
      .join(' · ');
  }

  // A negative balance reads as the amount followed by Dr, as on a bank statement.
  protected abs(paise: number): number {
    return Math.abs(paise);
  }
}
