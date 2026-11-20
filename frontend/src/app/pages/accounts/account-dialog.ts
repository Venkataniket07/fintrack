import { DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';
import { HttpErrorResponse } from '@angular/common/http';
import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { AccountsService, apiReason } from '../../accounts.service';
import { Account, AccountValues } from '../../models/account';
import { DialogFrame } from '../../shared/dialog-frame';
import { AccountForm } from '../../shared/account-form';

// Suggested in the bank field; the banks with a statement profile.
const REFERENCE_BANKS = ['HDFC', 'Indian Bank', 'SBI'];

export interface AccountDialogData {
  account: Account | null; // set: edit this account
  preset: Partial<AccountValues>; // a new account starts from these
}

// The account form in a popup. It saves through the accounts service and closes on success; a refusal stays in
// the popup beside the fields, so nothing typed is lost.
@Component({
  selector: 'app-account-dialog',
  imports: [AccountForm, DialogFrame],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <app-dialog-frame [title]="data.account ? 'Edit ' + data.account.name : 'Add an account'">
      <app-account-form
        [account]="data.account"
        [initial]="data.preset"
        [parents]="svc.accounts()"
        [bankHints]="banks"
        [busy]="saving()"
        [error]="error()"
        (submitted)="save($event)"
        (cancelled)="ref.close()"
      />
    </app-dialog-frame>
  `,
})
export class AccountDialog {
  protected readonly data = inject<AccountDialogData>(DIALOG_DATA);
  protected readonly ref = inject<DialogRef<Account | undefined>>(DialogRef);
  protected readonly svc = inject(AccountsService);
  protected readonly banks = REFERENCE_BANKS;
  protected readonly saving = signal(false);
  protected readonly error = signal('');

  protected save(values: AccountValues) {
    if (this.saving()) return;
    this.saving.set(true);
    this.error.set('');
    const target = this.data.account;
    const call = target ? this.svc.update(target.id, values) : this.svc.create(values);
    call.subscribe({
      next: (saved) => {
        this.saving.set(false);
        this.ref.close(saved);
      },
      error: (e: HttpErrorResponse) => {
        this.saving.set(false);
        this.error.set(apiReason(e));
      },
    });
  }
}
