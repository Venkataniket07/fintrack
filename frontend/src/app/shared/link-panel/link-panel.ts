import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  computed,
  effect,
  inject,
  input,
  output,
  signal,
  viewChild,
} from '@angular/core';
import { AccountsService, apiReason } from '../../accounts.service';
import { LoadState } from '../../load-state';
import { importFailure } from '../../api-error';
import { AccountValues } from '../../models/account';
import { LinkCandidates, Transaction } from '../../models/transaction';
import { AccountForm } from '../account-form';
import { TransactionsService } from '../../transactions.service';
import { TransfersService } from '../../transfers.service';
import { IsoDatePipe } from '../date';
import { Money } from '../money';
import { Dropdown } from '../dropdown';
import { LoadFailure } from '../load-failure';

// A refusal that means the rows on screen are out of date: nothing was linked, so show them as they are now.
const STALE = ['already_linked', 'transaction_not_found'];

// What a link by hand made: the link, the row it pairs with (or null for an account), and that account.
export interface LinkedEvent {
  linkId: number;
  other: Transaction | null;
  accountId: number | null;
}

// "Link to my account": the user says a row moved money to an account of theirs, or pairs it with the
// matching row of another account. Nothing is linked until they choose Link.
@Component({
  selector: 'app-link-panel',
  imports: [LoadFailure, AccountForm, Dropdown, IsoDatePipe, Money],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './link-panel.scss',
  templateUrl: './link-panel.html',
})
export class LinkPanel {
  readonly row = input.required<Transaction>();
  readonly linked = output<LinkedEvent>();
  readonly closed = output<void>();
  readonly stale = output<void>(); // the list's rows are out of date; reload them

  private readonly svc = inject(TransactionsService);
  private readonly transfers = inject(TransfersService);
  protected readonly accounts = inject(AccountsService);

  protected readonly mode = signal<'account' | 'row'>('account'); // what the row is linked to
  protected readonly choice = signal(''); // the picked account id, as the select holds it
  protected readonly pickedRow = signal<number | null>(null); // the picked row, in the row mode
  protected readonly candState = signal<LoadState>('loading');
  protected readonly candidates = signal<LinkCandidates>({ count: 0, items: [] });
  protected readonly busy = signal(false);
  protected readonly problem = signal('');
  protected readonly adding = signal(false); // the account form is open
  protected readonly creating = signal(false);
  protected readonly createProblem = signal('');
  // Every account but the row's own: a transfer needs two different accounts.
  protected readonly targets = computed(() =>
    this.accounts.accounts().filter((a) => a.id !== this.row().account_id),
  );
  protected readonly canLink = computed(() =>
    this.mode() === 'account' ? this.choice() !== '' : this.pickedRow() !== null,
  );
  private readonly names = computed(() => new Map(this.accounts.accounts().map((a) => [a.id, a.name])));
  private readonly picker = viewChild<ElementRef<HTMLSelectElement>>('picker');

  constructor() {
    // The panel opens on its account list, so that is where the focus goes.
    effect(() => this.picker()?.nativeElement.focus());
  }

  protected accountName(id: number): string {
    return this.names().get(id) ?? 'Account ' + id;
  }

  // Account: an own account with no statement. Row: the matching row of another account, which the API lists.
  protected setMode(mode: 'account' | 'row') {
    if (this.busy() || this.mode() === mode) return;
    this.mode.set(mode);
    this.problem.set('');
    this.pickedRow.set(null);
    if (mode === 'row') this.loadCandidates();
  }

  protected loadCandidates() {
    const t = this.row();
    this.candState.set('loading');
    this.svc.linkCandidates(t.id).subscribe({
      next: (c) => {
        if (this.row().id !== t.id) return; // the panel moved on
        this.candidates.set(c);
        this.candState.set('ready');
      },
      error: () => {
        if (this.row().id === t.id) this.candState.set('error');
      },
    });
  }

  protected pickAccount(e: Event) {
    this.choice.set((e.target as HTMLSelectElement).value);
  }

  // A new account is only selected here; the user still chooses Link.
  protected createAccount(values: AccountValues) {
    if (this.creating()) return;
    this.creating.set(true);
    this.createProblem.set('');
    this.accounts.create(values).subscribe({
      next: (created) => {
        this.creating.set(false);
        this.adding.set(false);
        this.choice.set(String(created.id));
      },
      error: (e: HttpErrorResponse) => {
        this.creating.set(false);
        this.createProblem.set(apiReason(e));
      },
    });
  }

  // The user's own link, confirmed at once. It is undone by removing it.
  protected link() {
    if (this.busy()) return;
    const t = this.row();
    const byRow = this.mode() === 'row';
    const other = byRow ? this.candidates().items.find((c) => c.id === this.pickedRow()) : undefined;
    const accountId = Number(this.choice());
    if (byRow ? !other : !accountId) return;
    this.busy.set(true);
    this.problem.set('');
    const body = other
      ? { transaction_id: t.id, other_transaction_id: other.id }
      : { transaction_id: t.id, account_id: accountId };
    this.transfers.linkManually(body).subscribe({
      next: (made) => {
        this.busy.set(false);
        this.linked.emit({ linkId: made.id, other: other ?? null, accountId: other ? null : accountId });
      },
      error: (e: HttpErrorResponse) => {
        this.busy.set(false);
        const failure = importFailure(e);
        this.problem.set(failure.message);
        // A row is in a link already: show the list, and the rows that fit, as they are now.
        if (STALE.includes(failure.code)) {
          this.stale.emit();
          if (byRow) {
            this.pickedRow.set(null);
            this.loadCandidates();
          }
        }
      },
    });
  }
}
