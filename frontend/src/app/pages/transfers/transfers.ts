import { NgTemplateOutlet } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  Injector,
  OnInit,
  afterNextRender,
  computed,
  inject,
  signal,
} from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { Observable } from 'rxjs';
import { AccountsService } from '../../accounts.service';
import { importFailure } from '../../imports.service';
import { Account } from '../../models/account';
import { TransferLink, TransferSide, TransferStatus } from '../../models/transfer';
import { Badge } from '../../shared/badge';
import { IsoDatePipe, formatIsoDate } from '../../shared/date';
import { EmptyState } from '../../shared/empty-state';
import { Money } from '../../shared/money';
import { TRANSFER_PAGE_SIZE, TransfersService } from '../../transfers.service';

interface Undo {
  label: string;
  run: () => Observable<unknown>;
  done: string; // announced when it worked
}

const TABS: readonly { status: TransferStatus; label: string }[] = [
  { status: 'suggested', label: 'Suggested' },
  { status: 'confirmed', label: 'Confirmed' },
  { status: 'rejected', label: 'Rejected' },
];

// A refusal that means the list on screen is out of date: nothing was changed, so show it as it is now.
const STALE = ['not_suggested', 'not_confirmed', 'not_rejected', 'transfer_not_found', 'already_linked'];

// Money moving between the user's own accounts, as a debit beside the credit it pairs with and the evidence
// for the pairing. The matcher only suggests: confirming and rejecting are the user's clicks, each undoable.
@Component({
  selector: 'app-transfers',
  imports: [Badge, EmptyState, IsoDatePipe, Money, NgTemplateOutlet, RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './transfers.scss',
  templateUrl: './transfers.html',
})
export class Transfers implements OnInit {
  protected readonly svc = inject(TransfersService);
  protected readonly accounts = inject(AccountsService);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly injector = inject(Injector);
  private readonly route = inject(ActivatedRoute);

  protected readonly tabs = TABS;
  protected readonly shown = signal<TransferStatus>('suggested');
  protected readonly finding = signal(false);
  protected readonly busyId = signal<number | null>(null);
  protected readonly problem = signal<{ id: number | null; message: string } | null>(null);
  protected readonly notice = signal(''); // announced after an action
  protected readonly undo = signal<Undo | null>(null);
  protected readonly first = computed(() => this.svc.offset() + 1);
  protected readonly last = computed(() => this.svc.offset() + this.svc.items().length);
  protected readonly hasNext = computed(() => this.svc.offset() + TRANSFER_PAGE_SIZE < this.svc.total());
  private readonly byId = computed(() => new Map(this.accounts.accounts().map((a) => [a.id, a])));
  // Cash is suggested only against exactly one cash account, so more than one needs saying.
  protected readonly cashAccounts = computed(() => this.accounts.accounts().filter((a) => a.kind === 'cash').length);

  // A link from another page can name the tab (?status=confirmed); anything else opens on Suggested.
  ngOnInit() {
    const asked = this.route.snapshot.queryParamMap.get('status');
    const tab = TABS.find((t) => t.status === asked);
    if (tab) this.shown.set(tab.status);
    this.accounts.load();
    this.svc.load(this.shown());
  }

  protected show(status: TransferStatus) {
    this.shown.set(status);
    this.clearMessages();
    this.svc.load(status);
  }

  protected reload() {
    this.svc.load(this.shown(), this.svc.offset());
  }

  protected page(delta: 1 | -1) {
    this.svc.load(this.shown(), Math.max(0, this.svc.offset() + delta * TRANSFER_PAGE_SIZE));
  }

  protected tabLabel(t: { status: TransferStatus; label: string }): string {
    return `${t.label} (${this.svc.counts()[t.status]})`;
  }

  protected plural(n: number, one: string, many: string): string {
    return n === 1 ? one : many;
  }

  protected day(iso: string): string {
    return iso.slice(0, 10);
  }

  // The deposit's balance is the statement's own figure on a date, never a computed one.
  protected deposit(side: TransferSide): Account | null {
    const a = this.byId().get(side.account_id);
    return a && a.kind === 'deposit' && a.snapshot ? a : null;
  }

  protected isCash(side: TransferSide): boolean {
    return this.byId().get(side.account_id)?.kind === 'cash';
  }

  protected snapshotSource(a: Account): string {
    return a.snapshot?.source === 'manual' ? 'entered by you' : 'from statement header';
  }

  // Look for new suggestions among rows that are in no link. The matcher never confirms.
  protected find() {
    if (this.finding()) return;
    this.finding.set(true);
    this.clearMessages();
    this.svc.match().subscribe({
      next: (r) => {
        this.finding.set(false);
        const n = r.suggested + r.sweeps + r.cash;
        this.notice.set(
          n === 0
            ? 'No new suggestions.'
            : `Found ${n} new ${this.plural(n, 'suggestion', 'suggestions')}. Nothing is applied until you confirm it.`,
        );
        this.svc.load(this.shown(), this.svc.offset(), true);
      },
      error: (e: HttpErrorResponse) => {
        this.finding.set(false);
        this.problem.set({ id: null, message: importFailure(e).message });
      },
    });
  }

  protected confirm(l: TransferLink) {
    this.act(l, this.svc.confirm(l.id), 'Confirmed. It is now left out of spending and income totals.', {
      label: 'Undo',
      run: () => this.svc.unlink(l.id),
      done: 'Back to suggestions.',
    });
  }

  protected reject(l: TransferLink) {
    this.act(l, this.svc.reject(l.id), 'Rejected. It will not be suggested again.', {
      label: 'Undo',
      run: () => this.svc.restore(l.id),
      done: 'Back to suggestions.',
    });
  }

  protected unlink(l: TransferLink) {
    const byHand = l.source === 'manual';
    this.act(l, this.svc.unlink(l.id), byHand ? 'Unlinked and removed.' : 'Unlinked. It is a suggestion again.', null);
  }

  protected restore(l: TransferLink) {
    this.act(l, this.svc.restore(l.id), 'Restored. It is a suggestion again.', null);
  }

  protected undoLast() {
    const u = this.undo();
    if (!u) return;
    this.clearMessages();
    u.run().subscribe({
      next: () => {
        this.notice.set(u.done);
        this.svc.load(this.shown(), this.svc.offset(), true);
        this.refocus();
      },
      error: (e: HttpErrorResponse) => {
        this.problem.set({ id: null, message: importFailure(e).message });
        this.svc.load(this.shown(), this.svc.offset(), true);
      },
    });
  }

  protected summary(l: TransferLink): string {
    const when = l.decided_at ? formatIsoDate(this.day(l.decided_at)) : '';
    if (l.status === 'confirmed') return `${l.source === 'manual' ? 'Linked by you' : 'Confirmed'} on ${when}`;
    if (l.status === 'rejected') return `Rejected on ${when}`;
    return '';
  }

  // Names the row, so a screen reader hears which of many buttons it is on.
  protected label(verb: string, l: TransferLink): string {
    const t = l.debit.transaction ?? l.credit.transaction;
    return `${verb} the transfer of ${formatIsoDate(t?.txn_date)} from ${l.debit.account_name} to ${l.credit.account_name}`;
  }

  private act(l: TransferLink, call: Observable<unknown>, message: string, undo: Undo | null) {
    if (this.busyId() !== null) return;
    this.busyId.set(l.id);
    this.clearMessages();
    call.subscribe({
      next: () => {
        this.busyId.set(null);
        this.notice.set(message);
        this.undo.set(undo);
        this.svc.load(this.shown(), this.svc.offset(), true);
        this.refocus();
      },
      error: (e: HttpErrorResponse) => {
        this.busyId.set(null);
        const failure = importFailure(e);
        this.problem.set({ id: l.id, message: failure.message });
        if (STALE.includes(failure.code)) this.svc.load(this.shown(), this.svc.offset(), true);
      },
    });
  }

  private clearMessages() {
    this.notice.set('');
    this.problem.set(null);
    this.undo.set(null);
  }

  // The button that was pressed is gone with its card, so the list's heading takes the focus.
  private refocus() {
    afterNextRender(() => this.host.nativeElement.querySelector<HTMLElement>('[data-list-heading]')?.focus(), {
      injector: this.injector,
    });
  }
}
