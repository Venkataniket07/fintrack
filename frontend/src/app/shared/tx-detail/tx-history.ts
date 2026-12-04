import { Dialog, DialogRef } from '@angular/cdk/dialog';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  Injector,
  afterNextRender,
  computed,
  effect,
  inject,
  signal,
  untracked,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Transaction } from '../../models/transaction';
import { formatInr } from '../inr';
import { TransactionsService } from '../../transactions.service';
import { FRAME_CONFIG } from '../dialog-frame';
import { PastRows } from './past-rows';
import { TxDetailSession } from './tx-detail-session';
import { TxHistoryAll, TxHistoryAllData } from './tx-history-all';

const PREVIEW = 3;

// The last few other payments (each replaces the open details with its own) to the row's payee, and a way to see all of
// them in a second popup. The API has no "other than this row", so one more row than shown is asked for and the open row
// is left out here.
@Component({
  selector: 'app-tx-history',
  imports: [PastRows],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './tx-history.scss',
  templateUrl: './tx-history.html',
})
export class TxHistory {
  private readonly session = inject(TxDetailSession);
  private readonly svc = inject(TransactionsService);
  private readonly dialog = inject(Dialog);
  private readonly destroyRef = inject(DestroyRef);
  private readonly injector = inject(Injector);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  // Coming back from a payment opened here: the one to put the keyboard on once the list is drawn.
  private returnTo = this.session.data.moved?.how === 'back' ? this.session.data.moved.from : null;

  private readonly partyId = this.session.data.row.payee_id;
  protected readonly payee = computed(() => this.session.row().payee_name ?? '');
  private readonly fetched = signal<Transaction[]>([]);
  protected readonly others = computed(() => this.fetched().map((t) => this.svc.latest(t)));
  protected readonly count = signal(0); // payments to the payee apart from this row
  protected readonly amount = signal(0); // what they come to, in paise, debits and credits alike
  protected readonly failed = signal(false);

  // The popup of every payment hands its pick to these details, so it must not outlive them (the width can cross
  // the pane's and replace them while it is open).
  private all: DialogRef<unknown, TxHistoryAll> | null = null;

  constructor() {
    this.destroyRef.onDestroy(() => this.all?.close());
    this.load();
    let seen = 0;
    effect(() => {
      const n = this.session.otherRowsChanged();
      if (n === seen) return;
      seen = n;
      untracked(() => this.load());
    });
  }

  protected load() {
    if (this.partyId === null) return;
    this.failed.set(false);
    this.svc
      .payeeRows(this.partyId, PREVIEW + 1, 0)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (page) => {
          const id = this.session.data.row.id;
          this.fetched.set(page.items.filter((t) => t.id !== id).slice(0, PREVIEW));
          this.count.set(Math.max(0, page.total - 1));
          this.amount.set(Math.max(0, page.amount_paise - this.session.data.row.amount_paise));
          this.refocus();
        },
        error: () => this.failed.set(true),
      });
  }

  private refocus() {
    const id = this.returnTo;
    this.returnTo = null;
    if (id === null) return;
    afterNextRender(
      () => this.host.nativeElement.querySelector<HTMLElement>(`[data-past="${id}"]`)?.focus(),
      { injector: this.injector },
    );
  }

  protected showAll(opener: HTMLElement) {
    if (this.partyId === null) return;
    const data: TxHistoryAllData = {
      partyId: this.partyId,
      payee: this.payee(),
      open: (row) => this.follow(row),
    };
    const all = this.dialog.open(TxHistoryAll, {
      data,
      injector: this.injector,
      ...FRAME_CONFIG,
      panelClass: [...(FRAME_CONFIG.panelClass as string[]), 'ft-history'],
      restoreFocus: opener,
    });
    this.all = all;
    all.closed.subscribe(() => (this.all = null));
  }

  protected follow(row: Transaction) {
    this.session.leave(() => this.session.data.open?.(row));
  }

  protected readonly preview = PREVIEW;
  protected readonly money = formatInr;
}
