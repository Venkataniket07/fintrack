import { ChangeDetectionStrategy, Component, inject, input } from '@angular/core';
import { AccountsService } from '../../accounts.service';
import { Transaction } from '../../models/transaction';
import { IsoDatePipe } from '../date';
import { Money } from '../money';

// A payee's other rows in short: date, who it went to and from which account, and the signed amount.
@Component({
  selector: 'app-past-rows',
  imports: [IsoDatePipe, Money],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styles: `
    ul {
      margin: 0;
      padding: 0;
      list-style: none;
    }
    .past-row {
      display: grid;
      grid-template-columns: 1fr auto;
      gap: 2px 12px;
      padding: 10px 0;
      border-top: 1px solid var(--ft-border);
    }
    .past-row:first-child {
      border-top: 0;
    }
    .s {
      color: var(--ft-text-2);
      font-size: var(--ft-fs-small);
    }
    .past-row app-money {
      text-align: right;
    }
  `,
  template: `
    <ul>
      @for (t of rows(); track t.id) {
        <li class="past-row">
          <div>
            {{ t.txn_date | isoDate }}
            <div class="s">
              {{ t.person_name ?? 'No person' }}{{ origin(t) }} · {{ accountName(t.account_id) }}
            </div>
          </div>
          <app-money
            [paise]="t.direction === 'debit' ? -t.amount_paise : t.amount_paise"
            [signed]="true"
            [tone]="t.direction === 'debit' ? 'expense' : 'income'"
          />
        </li>
      }
    </ul>
  `,
})
export class PastRows {
  readonly rows = input.required<Transaction[]>();
  private readonly accounts = inject(AccountsService);

  // Whose choice the person is, when the row has one.
  protected origin(t: Transaction): string {
    return t.person_name === null ? '' : t.person_source === 'manual' ? ' · set by you' : t.person_source === 'link' ? ' · linked by you' : '';
  }

  protected accountName(id: number): string {
    return this.accounts.accounts().find((a) => a.id === id)?.name ?? 'Account ' + id;
  }
}
