import { Dialog } from '@angular/cdk/dialog';
import { NgTemplateOutlet } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  computed,
  effect,
  inject,
  linkedSignal,
  untracked,
} from '@angular/core';
import { AccountsService } from '../../accounts.service';
import { Account, AccountValues } from '../../models/account';
import { AccountCoverage } from '../../models/history';
import { IsoDatePipe, formatIsoDate } from '../../shared/date';
import { EmptyState } from '../../shared/empty-state';
import { FRAME_CONFIG } from '../../shared/dialog-frame';
import { InfoButton } from '../../shared/info';
import { Money } from '../../shared/money';
import { daysIn } from '../../shared/range';
import { initials } from '../../shared/row-text';
import { AccountDialog, AccountDialogData } from './account-dialog';
import { KIND_LABEL } from '../../shared/account-form';
import { OwnPayees } from './own-payees';
import { ImportLauncher } from '../../shared/open-import';
import { LoadFailure } from '../../shared/load-failure';

// The days an account's statements cover, as parts of the span from the first to the last, with the gaps in words.
interface CoverageBar {
  parts: { left: number; width: number }[];
  label: string;
  gaps: string; // empty: no day is missing
}

function barOf(c: AccountCoverage): CoverageBar {
  const from = c.ranges[0].period_from;
  const total = daysIn(from, c.ranges[c.ranges.length - 1].period_to);
  const pct = (days: number) => Math.round((days / total) * 10_000) / 100;
  const covered = c.ranges.reduce((n, r) => n + daysIn(r.period_from, r.period_to), 0);
  return {
    parts: c.ranges.map((r) => ({
      left: pct(daysIn(from, r.period_from) - 1),
      width: pct(daysIn(r.period_from, r.period_to)),
    })),
    label: `${c.account_name}: a statement for ${covered} of ${total} days`,
    gaps: c.gaps
      .map((g) =>
        g.period_from === g.period_to
          ? formatIsoDate(g.period_from)
          : `${formatIsoDate(g.period_from)} to ${formatIsoDate(g.period_to)}`,
      )
      .join('; '),
  };
}

@Component({
  selector: 'app-accounts',
  imports: [LoadFailure, EmptyState, InfoButton, IsoDatePipe, Money, NgTemplateOutlet, OwnPayees],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './accounts.scss',
  templateUrl: './accounts.html',
})
export class Accounts implements OnInit {
  protected readonly svc = inject(AccountsService);
  protected readonly importer = inject(ImportLauncher);
  private readonly dialogs = inject(Dialog);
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
  protected readonly bars = computed(
    () =>
      new Map(
        (this.svc.coverage() ?? []).filter((c) => c.ranges.length).map((c) => [c.account_id, barOf(c)]),
      ),
  );
  // A waiting name puts its question first. It stays there once answered, so the card does not jump away from
  // under the person answering.
  protected readonly nameFirst = linkedSignal<number, boolean>({
    source: () => this.svc.pendingNames().length,
    computation: (waiting, before) => waiting > 0 || (before?.value ?? false),
  });

  constructor() {
    // Every load of the accounts (an import asks for one) reads the coverage again.
    effect(() => {
      if (this.svc.state() === 'ready') untracked(() => this.svc.loadCoverage());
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
