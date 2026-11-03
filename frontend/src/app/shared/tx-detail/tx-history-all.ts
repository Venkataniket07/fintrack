import { DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';
import { ChangeDetectionStrategy, Component, DestroyRef, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Transaction } from '../../models/transaction';
import { TransactionsService } from '../../transactions.service';
import { PastRows } from './past-rows';

const PAGE = 50;

// What the detail panel hands the second popup: the payee's id and the name to show.
export interface TxHistoryAllData {
  partyId: number;
  payee: string;
}

// Every payment to one payee, newest first, fifty at a time. Back closes it and the row's popup is still there.
// Under 640 px it fills the screen, so it replaces the first popup while it is open.
@Component({
  selector: 'app-tx-history-all',
  imports: [PastRows],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styles: `
    :host {
      display: block;
      box-sizing: border-box;
      width: min(520px, calc(100vw - 32px));
      padding: 16px 24px 24px;
    }
    header {
      display: flex;
      align-items: center;
      gap: 12px;
      margin-bottom: 8px;
    }
    h2 {
      margin: 0;
      font-size: var(--ft-fs-title);
      line-height: var(--ft-lh-title);
      overflow-wrap: anywhere;
    }
    .hint {
      margin: 0 0 8px;
      color: var(--ft-text-2);
      font-size: var(--ft-fs-label);
    }
    .more {
      margin-top: 8px;
    }
    @media (max-width: 640px) {
      :host {
        width: 100vw;
        padding: 12px 16px 20px;
      }
    }
  `,
  template: `
    <header>
      <button type="button" class="small" (click)="ref.close()">Back</button>
      <h2 id="tx-history-title">All payments to {{ data.payee }}</h2>
    </header>
    @if (total() > 0) {
      <p class="hint">{{ total() }} {{ total() === 1 ? 'row' : 'rows' }}</p>
    }
    <app-past-rows [rows]="rows()" />
    @if (failed()) {
      <p class="hint" role="alert">Payments could not be loaded.</p>
    }
    @if (rows().length < total() || failed()) {
      <button type="button" class="more" [disabled]="loading()" (click)="more()">
        {{ failed() ? 'Try again' : 'Show more' }}
      </button>
    }
  `,
})
export class TxHistoryAll {
  protected readonly data = inject<TxHistoryAllData>(DIALOG_DATA);
  protected readonly ref = inject<DialogRef<void>>(DialogRef);
  private readonly svc = inject(TransactionsService);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly rows = signal<Transaction[]>([]);
  protected readonly total = signal(0);
  protected readonly loading = signal(false);
  protected readonly failed = signal(false);

  constructor() {
    this.more();
  }

  protected more() {
    this.loading.set(true);
    this.failed.set(false);
    this.svc
      .payeeRows(this.data.partyId, PAGE, this.rows().length)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (page) => {
          this.rows.update((r) => [...r, ...page.items]);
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
