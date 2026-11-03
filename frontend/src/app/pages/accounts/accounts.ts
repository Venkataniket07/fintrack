import { Dialog } from '@angular/cdk/dialog';
import { HttpErrorResponse } from '@angular/common/http';
import { ChangeDetectionStrategy, Component, ElementRef, OnInit, computed, inject, signal } from '@angular/core';
import { AccountsService, apiReason } from '../../accounts.service';
import { Account, AccountValues, SnapshotSource } from '../../models/account';
import { IsoDatePipe } from '../../shared/date';
import { EmptyState } from '../../shared/empty-state';
import { Money } from '../../shared/money';
import { AccountDetail, AccountDetailData } from './account-detail';
import { AccountForm, KIND_LABEL } from './account-form';
import { OwnUpiIds } from './own-upi-ids';

// Suggested in the bank field; the banks with a statement profile.
const REFERENCE_BANKS = ['HDFC', 'Indian Bank', 'SBI'];

const SOURCE: Record<SnapshotSource, string> = {
  statement_header: 'from statement header',
  statement_footer: 'from statement footer',
  manual: 'entered by you',
};

const CASH_NOTE =
  'A cash account has no statement. ATM withdrawals and cash deposits are suggested as moves to and from it on the Transfers page.';

@Component({
  selector: 'app-accounts',
  imports: [AccountForm, EmptyState, Money, IsoDatePipe, OwnUpiIds],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './accounts.scss',
  templateUrl: './accounts.html',
})
export class Accounts implements OnInit {
  protected readonly svc = inject(AccountsService);
  private readonly dialogs = inject(Dialog);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly names = computed(() => new Map(this.svc.accounts().map((a) => [a.id, a.name])));

  // The form: closed, a new account, or the account being edited.
  protected readonly form = signal<'new' | Account | null>(null);
  protected readonly saving = signal(false);
  protected readonly formError = signal('');
  protected readonly banks = REFERENCE_BANKS;
  // What a new account starts from: nothing, or the Cash type when it was started from the cash offer.
  protected readonly preset = signal<Partial<AccountValues>>({});
  // Cash rows are suggested only against exactly one cash account: offer one when there is none and
  // there is something to take cash from, and say so when there are several.
  protected readonly cashCount = computed(() => this.svc.accounts().filter((a) => a.kind === 'cash').length);

  ngOnInit() {
    this.svc.load();
  }

  // One account's details in a dialog; Edit there opens the form on this page.
  protected details(a: Account) {
    const opener = this.host.nativeElement.querySelector<HTMLElement>(`[data-open="${a.id}"]`);
    const data: AccountDetailData = {
      account: a,
      kind: this.kind(a),
      detail: this.detail(a),
      source: a.snapshot ? this.source(a.snapshot.source) : '',
      note: a.kind === 'cash' ? CASH_NOTE : '',
    };
    const ref = this.dialogs.open<'edit' | undefined>(AccountDetail, {
      data,
      panelClass: 'ft-dialog',
      backdropClass: 'ft-dialog-backdrop',
      ariaLabelledBy: 'account-detail-title',
      restoreFocus: opener ?? true,
    });
    ref.closed.subscribe((action) => {
      if (action === 'edit') this.open(a);
    });
  }

  protected open(target: 'new' | Account, start: Partial<AccountValues> = {}) {
    this.preset.set(start);
    this.form.set(target);
    this.formError.set('');
  }

  protected close() {
    this.form.set(null);
  }

  protected edited(): Account | null {
    const f = this.form();
    return f === 'new' ? null : f;
  }

  protected save(values: AccountValues) {
    const target = this.edited();
    if (this.saving()) return;
    this.saving.set(true);
    this.formError.set('');
    const call = target ? this.svc.update(target.id, values) : this.svc.create(values);
    call.subscribe({
      next: () => {
        this.saving.set(false);
        this.form.set(null);
      },
      error: (e: HttpErrorResponse) => {
        this.saving.set(false);
        this.formError.set(apiReason(e));
      },
    });
  }

  protected kind(a: Account): string {
    return KIND_LABEL[a.kind];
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
