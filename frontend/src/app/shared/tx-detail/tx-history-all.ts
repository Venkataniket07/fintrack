import { DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';
import { ChangeDetectionStrategy, Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Transaction } from '../../models/transaction';
import { TransactionsService } from '../../transactions.service';
import { DialogFrame } from '../dialog-frame';
import { Icon } from '../icon';
import { PastRows } from './past-rows';
import type { TxDetailData } from './tx-detail-session';

const PAGE = 50;

// What the detail panel hands the second popup: the payee's id and the name to show, and how to show a picked row in
// the details it came from.
export interface TxHistoryAllData {
  partyId: number;
  payee: string;
  open: NonNullable<TxDetailData['open']>;
}

// Every payment to one payee, newest first, fifty at a time. Picking one closes it and shows that payment in the
// details; closing it otherwise leaves the details there. The Back arrow shows only under 640 px, where it fills the
// screen and so stands in for the details while it is open.
@Component({
  selector: 'app-tx-history-all',
  imports: [DialogFrame, Icon, PastRows],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styles: `
    :host {
      display: block;
    }
    .hint {
      margin: 0 0 8px;
      color: var(--ft-text-2);
      font-size: var(--ft-fs-label);
    }
    .more {
      margin-top: 8px;
    }
    .back {
      display: none;
      width: 40px;
      padding: 0;
      justify-content: center;
      border-color: transparent;
    }
    @media (max-width: 640px) {
      .back {
        display: inline-flex;
      }
    }
  `,
  template: `
    <app-dialog-frame [title]="'All payments to ' + data.payee">
      <button frameBack type="button" class="back" aria-label="Back to the transaction" (click)="ref.close()">
        <app-icon name="left" />
      </button>
      @if (total() > 0) {
        <p class="hint">{{ total() }} {{ total() === 1 ? 'row' : 'rows' }}</p>
      }
      <app-past-rows [rows]="rows()" (pick)="openRow($event)" />
      @if (failed()) {
        <p class="hint" role="alert">Payments could not be loaded.</p>
      }
      @if (rows().length < total() || failed()) {
        <button type="button" class="more" [disabled]="loading()" (click)="more()">
          {{ failed() ? 'Try again' : 'Show more' }}
        </button>
      }
    </app-dialog-frame>
  `,
})
export class TxHistoryAll {
  protected readonly data = inject<TxHistoryAllData>(DIALOG_DATA);
  protected readonly ref = inject<DialogRef<void>>(DialogRef);
  private readonly svc = inject(TransactionsService);
  private readonly destroyRef = inject(DestroyRef);

  private readonly fetched = signal<Transaction[]>([]);
  protected readonly rows = computed(() => this.fetched().map((t) => this.svc.latest(t)));
  protected readonly total = signal(0);
  protected readonly loading = signal(false);
  protected readonly failed = signal(false);

  constructor() {
    this.more();
  }

  protected openRow(row: Transaction) {
    this.data.open(row);
    this.ref.close();
  }

  protected more() {
    this.loading.set(true);
    this.failed.set(false);
    this.svc
      .payeeRows(this.data.partyId, PAGE, this.fetched().length)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (page) => {
          this.fetched.update((r) => [...r, ...page.items]);
          this.total.set(page.total);
          this.loading.set(false);
        },
        error: () => {
          this.failed.set(true);
          this.loading.set(false);
        },
      });
  }
}
