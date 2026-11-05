import { Dialog } from '@angular/cdk/dialog';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  computed,
  inject,
  signal,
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

// The last few other payments to the row's payee, and a way to see all of them in a second popup. The API has
// no "other than this row", so one more row than shown is asked for and the open row is left out here.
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

  private readonly partyId = this.session.data.row.payee_id;
  protected readonly payee = computed(() => this.session.row().payee_name ?? '');
  protected readonly others = signal<Transaction[]>([]);
  protected readonly count = signal(0); // payments to the payee apart from this row
  protected readonly amount = signal(0); // what they come to, in paise, debits and credits alike
  protected readonly failed = signal(false);

  constructor() {
    this.load();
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
          this.others.set(page.items.filter((t) => t.id !== id).slice(0, PREVIEW));
          this.count.set(Math.max(0, page.total - 1));
          this.amount.set(Math.max(0, page.amount_paise - this.session.data.row.amount_paise));
        },
        error: () => this.failed.set(true),
      });
  }

  protected showAll(opener: HTMLElement) {
    if (this.partyId === null) return;
    const data: TxHistoryAllData = { partyId: this.partyId, payee: this.payee() };
    this.dialog.open(TxHistoryAll, {
      data,
      ...FRAME_CONFIG,
      panelClass: [...(FRAME_CONFIG.panelClass as string[]), 'ft-history'],
      restoreFocus: opener,
    });
  }

  protected readonly preview = PREVIEW;
  protected readonly money = formatInr;
}
