import { ChangeDetectionStrategy, Component, inject, input, output } from '@angular/core';
import { AccountsService } from '../../accounts.service';
import { Transaction } from '../../models/transaction';
import { IsoDatePipe } from '../date';
import { Money } from '../money';

// A payee's other rows in short: date, who it went to and from which account, and the signed amount. A row is a
// button that hands the transaction to the one that listed it, to open its details.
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
      border-top: 1px solid var(--ft-border);
    }
    .past-row:first-child {
      border-top: 0;
    }
    .past-open {
      display: grid;
      grid-template-columns: 1fr auto;
      gap: 2px 12px;
      width: 100%;
      height: auto;
      min-height: 0;
      padding: 10px 8px;
      border: 0;
      border-radius: var(--ft-radius-nested);
      background: transparent;
      color: inherit;
      font: inherit;
      text-align: left;
    }
    .past-open:hover {
      background: var(--ft-raised);
    }
    .past-open:focus-visible {
      outline: 2px solid var(--ft-text);
      outline-offset: -2px;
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
          <button type="button" class="past-open" (click)="pick.emit({ row: t, opener: $any($event.currentTarget) })">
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
          </button>
        </li>
      }
    </ul>
  `,
})
export class PastRows {
  readonly rows = input.required<Transaction[]>();
  readonly pick = output<{ row: Transaction; opener: HTMLElement }>();
  private readonly accounts = inject(AccountsService);

  // Whose choice the person is, when the row has one.
  protected origin(t: Transaction): string {
    return t.person_name === null ? '' : t.person_source === 'manual' ? ' · set by you' : t.person_source === 'link' ? ' · linked by you' : '';
  }

  protected accountName(id: number): string {
    return this.accounts.accounts().find((a) => a.id === id)?.name ?? 'Account ' + id;
  }
}
