import { Dialog } from '@angular/cdk/dialog';
import { ChangeDetectionStrategy, Component, OnInit, computed, effect, inject, untracked } from '@angular/core';
import { AccountsService } from '../../accounts.service';
import { Account, AccountValues } from '../../models/account';
import { IsoDatePipe, formatIsoDate } from '../../shared/date';
import { EmptyState } from '../../shared/empty-state';
import { FRAME_CONFIG } from '../../shared/dialog-frame';
import { InfoButton } from '../../shared/info';
import { Money } from '../../shared/money';
import { initials } from '../../shared/row-text';
import { Snackbar } from '../../shared/snackbar';
import { AccountDialog, AccountDialogData } from './account-dialog';
import { KIND_LABEL } from './account-form';
import { OwnPayees } from './own-payees';
import { ImportLauncher } from '../../shared/open-import';

@Component({
  selector: 'app-accounts',
  imports: [EmptyState, InfoButton, IsoDatePipe, Money, OwnPayees],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './accounts.scss',
  templateUrl: './accounts.html',
})
export class Accounts implements OnInit {
  protected readonly svc = inject(AccountsService);
  protected readonly importer = inject(ImportLauncher);
  private readonly dialogs = inject(Dialog);
  private readonly bar = inject(Snackbar);
  private readonly names = computed(() => new Map(this.svc.accounts().map((a) => [a.id, a.name])));

  // Cash rows are suggested only against exactly one cash account: offer one when there is none, and say so when
  // there are several.
  protected readonly cash = computed(() => this.svc.accounts().filter((a) => a.kind === 'cash'));
  protected readonly accountCount = computed(() => {
    const n = this.svc.accounts().length;
    return `${n} ${n === 1 ? 'account' : 'accounts'}`;
  });
  protected readonly nameCount = computed(() => {
    const n = this.svc.pendingNames().length;
    return n ? `${n} to answer` : 'None to answer';
  });
  protected readonly initials = initials;

  constructor() {
    // What the service says about a save or an answer is also said in the small note, as on the other pages.
    effect(() => {
      const note = this.svc.notice();
      if (note) untracked(() => this.bar.show(note));
    });
  }

  ngOnInit() {
    this.svc.load();
  }

  // The add and edit form is a popup; the service says what was saved.
  protected open(target: 'new' | Account, preset: Partial<AccountValues> = {}) {
    const data: AccountDialogData = { account: target === 'new' ? null : target, preset };
    this.dialogs.open(AccountDialog, {
      ...FRAME_CONFIG,
      data,
      restoreFocus: target === 'new' ? true : `[data-edit="${target.id}"]`,
    });
  }

  protected kind(a: Account): string {
    return KIND_LABEL[a.kind];
  }

  // The name with its bank and the last four digits of its number, as the mockup writes it.
  protected title(a: Account): string {
    const last4 = /(\d{4})$/.exec(a.account_no_masked ?? '')?.[1];
    const bank = [a.bank, last4 ? `••${last4}` : null].filter(Boolean).join(' ');
    return bank ? `${a.name} · ${bank}` : a.name;
  }

  // What the balance check and the dates say about the account, as a pill: tone and words. A failed check is always
  // said; a pass only while the account is up to date, because "no statement after" is then the news.
  protected pill(a: Account): { tone: 'good' | 'bad' | 'warn' | 'quiet'; text: string } | null {
    const s = a.statements;
    if (!s) return null;
    if (s.balance_check === 'fail') return { tone: 'bad', text: 'Balance check failed' };
    if (s.balance_check === 'accepted') return { tone: 'warn', text: 'Balance breaks accepted' };
    if (s.behind) return { tone: 'quiet', text: 'No statement after ' + formatIsoDate(s.period_to) };
    return s.balance_check === 'pass' ? { tone: 'good', text: 'Balance matches' } : null;
  }

  // The account a deposit is swept from, when it has one.
  protected sweepsFrom(a: Account): string | null {
    return a.parent_account_id === null ? null : (this.names().get(a.parent_account_id) ?? null);
  }

  // A negative balance reads as the amount followed by Dr, as on a bank statement.
  protected abs(paise: number): number {
    return Math.abs(paise);
  }
}
