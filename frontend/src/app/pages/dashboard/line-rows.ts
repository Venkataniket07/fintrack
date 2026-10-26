import { DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';
import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { TransactionFilter } from '../../models/transaction';
import { TxList } from '../../shared/tx-list/tx-list';

// What the dashboard hands the dialog: the line as the dashboard shows it, and how to tell the dashboard that
// a row changed (its totals may have moved).
export interface LineRowsData {
  title: string; // the line's label
  period: string; // "01 Oct 2026 to 26 Oct 2026"
  figures: string; // the line's count and amount, as the dashboard shows them
  note?: string; // a word on what the line is, such as "Not income"
  filter: TransactionFilter;
  changed: () => void;
}

// The rows behind one line of a dashboard total, listed with the Transactions page's list: paging, and a
// dialog of full details for each row. Its count equals the line's count.
@Component({
  selector: 'app-line-rows',
  imports: [TxList],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './line-rows.scss',
  template: `
    <div class="lines">
      <header>
        <div>
          <h2 id="line-rows-title">{{ data.title }}</h2>
          <p class="sub">{{ data.period }}</p>
          <p class="figures">{{ data.figures }}</p>
          @if (data.note) {
            <p class="sub">{{ data.note }}</p>
          }
        </div>
        <button type="button" (click)="ref.close()">Close</button>
      </header>
      <app-tx-list [filter]="data.filter" [locked]="true" (changed)="data.changed()" />
    </div>
  `,
})
export class LineRows {
  protected readonly data = inject<LineRowsData>(DIALOG_DATA);
  protected readonly ref = inject<DialogRef<void>>(DialogRef);
}
