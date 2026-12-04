import { DIALOG_DATA } from '@angular/cdk/dialog';
import { NgComponentOutlet } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  Injector,
  Signal,
  computed,
  inject,
} from '@angular/core';
import { TxDetail } from './tx-detail';
import type { TxDetailData } from './tx-detail-session';

// What the list hands the popup: the details to show now, which it swaps as a related payment is followed.
export interface TxDetailHostData {
  detail: Signal<TxDetailData | null>;
}

// The popup's content. The details are built again for each row, so a related payment replaces them inside the same
// popup instead of opening another over it.
@Component({
  selector: 'app-tx-detail-host',
  imports: [NgComponentOutlet],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (injector(); as inj) {
      <ng-container *ngComponentOutlet="Detail; injector: inj" />
    }
  `,
})
export class TxDetailHost {
  private readonly source = inject<TxDetailHostData>(DIALOG_DATA).detail;
  private readonly parent = inject(Injector);
  protected readonly Detail = TxDetail;
  protected readonly injector = computed(() => {
    const data = this.source();
    return (
      data &&
      Injector.create({
        parent: this.parent,
        providers: [{ provide: DIALOG_DATA, useValue: data }],
      })
    );
  });
}
