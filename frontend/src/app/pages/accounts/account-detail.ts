import { DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';
import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { Account } from '../../models/account';
import { IsoDatePipe } from '../../shared/date';
import { Money } from '../../shared/money';

// What the accounts page hands the dialog: the account and its words, as the page writes them elsewhere.
export interface AccountDetailData {
  account: Account;
  kind: string; // "Savings"
  detail: string; // bank, masked number and, for a deposit, the account it sweeps from
  source: string; // where the balance came from, in words
  note: string; // what else to know about this kind of account; empty for most
}

// One account's details. Editing it opens the form on the page; nothing is saved from here.
@Component({
  selector: 'app-account-detail',
  imports: [IsoDatePipe, Money],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './account-detail.scss',
  template: `
    <div class="detail">
      <header>
        <div>
          <h2 id="account-detail-title">{{ account.name }}</h2>
          <p class="sub">{{ data.kind }}</p>
        </div>
        <button type="button" (click)="ref.close()">Close</button>
      </header>
      <dl class="facts">
        <div>
          <dt>Bank and number</dt>
          <dd>{{ data.detail || 'None recorded' }}</dd>
        </div>
        <div>
          <dt>Last balance</dt>
          <dd>
            @if (account.snapshot; as s) {
              <app-money [paise]="abs(s.balance_paise)" />@if (s.balance_paise < 0) {
                Dr
              }{{ ' ' }}<span class="sub">as of {{ s.snapshot_date | isoDate }}, {{ data.source }}</span>
            } @else {
              No balance recorded
            }
          </dd>
        </div>
      </dl>
      @if (data.note) {
        <p class="sub">{{ data.note }}</p>
      }
      <div class="actions">
        <button type="button" [attr.aria-label]="'Edit ' + account.name" (click)="ref.close('edit')">Edit</button>
      </div>
    </div>
  `,
})
export class AccountDetail {
  protected readonly data = inject<AccountDetailData>(DIALOG_DATA);
  protected readonly ref = inject<DialogRef<'edit' | undefined>>(DialogRef);
  protected readonly account = this.data.account;

  // A negative balance reads as the amount followed by Dr, as on a bank statement.
  protected abs(paise: number): number {
    return Math.abs(paise);
  }
}
