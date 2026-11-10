import { Dialog } from '@angular/cdk/dialog';
import { Injector } from '@angular/core';
import { Transaction } from '../../models/transaction';
import { FRAME_CONFIG } from '../dialog-frame';
import type { TxDetailData } from './tx-detail-session';

// A row picked in the past payments opens its own details over the popup that lists it. The detail is loaded when
// asked for: it holds the history, which opens rows, and the two cannot import each other.
export async function openRowDetail(
  dialog: Dialog,
  injector: Injector,
  row: Transaction,
  from: Pick<TxDetailData, 'changed' | 'reload'>,
  opener: HTMLElement,
) {
  const { TxDetail } = await import('./tx-detail');
  const data: TxDetailData = { row, changed: from.changed, reload: from.reload };
  dialog.open(TxDetail, { data, injector, ...FRAME_CONFIG, restoreFocus: opener });
}
