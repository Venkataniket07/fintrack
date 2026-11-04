import { DialogRef } from '@angular/cdk/dialog';
import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Badge } from '../badge';
import { TxDetailSession } from './tx-detail-session';

// A suggested transfer for the row, under the fields: how strong the match is and that nothing is decided yet.
// The decision is made on the Transfers page, so the link goes there and leaves the dialog behind.
@Component({
  selector: 'app-tx-transfer-suggestion',
  imports: [Badge, RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './tx-transfer-suggestion.scss',
  templateUrl: './tx-transfer-suggestion.html',
})
export class TxTransferSuggestion {
  private readonly ref = inject<DialogRef<void>>(DialogRef);
  protected readonly row = inject(TxDetailSession).row;

  protected leave() {
    this.ref.close();
  }
}
