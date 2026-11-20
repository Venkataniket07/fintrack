import { DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';
import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { HistoryItem } from '../../models/history';
import { Badge } from '../../shared/badge';
import { IsoDatePipe, localDay } from '../../shared/date';

// What the history page hands the dialog: the import and where its stored file can be downloaded from.
export interface HistoryDetailData {
  item: HistoryItem;
  fileUrl: string;
  check: string; // the balance check in words
}

// What the user chose to do with the import. The page confirms each one first; nothing runs from here.
export type HistoryAction = 'undo' | 'delete';

const BYTES = ['B', 'kB', 'MB'] as const;

// One import's details and the actions on it. Undo and Delete file close this and ask on the page.
@Component({
  selector: 'app-history-detail',
  imports: [Badge, IsoDatePipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './history-detail.scss',
  template: `
    <div class="detail">
      <header>
        <div>
          <h2 id="history-detail-title">{{ item.file_name }}</h2>
          <p class="sub">{{ item.account_name }} · {{ item.bank }} · {{ item.file_type }}</p>
          @if (item.status === 'undone' && item.undone_at) {
            <app-badge>Undone {{ day(item.undone_at) | isoDate }}</app-badge>
          }
        </div>
        <button type="button" (click)="ref.close()">Close</button>
      </header>
      <dl class="facts">
        <div>
          <dt>Period</dt>
          <dd>
            @if (item.period_from && item.period_to) {
              {{ item.period_from | isoDate }} to {{ item.period_to | isoDate }}
            } @else {
              No period recorded
            }
          </dd>
        </div>
        <div>
          <dt>Rows</dt>
          <dd>{{ item.rows_new }} new, {{ item.rows_duplicate }} {{ item.rows_duplicate === 1 ? 'duplicate' : 'duplicates' }}</dd>
        </div>
        <div>
          <dt>Balance check</dt>
          <dd>
            {{ data.check }}
            @if (item.breaks_accepted) {
              <app-badge tone="expense">Imported with breaks ({{ item.balance_breaks }})</app-badge>
            }
          </dd>
        </div>
        <div>
          <dt>Imported</dt>
          <dd>{{ day(item.created_at) | isoDate }}</dd>
        </div>
        <div>
          <dt>Stored file</dt>
          <dd>
            @if (item.file_stored) {
              Kept{{ size() }}
            } @else if (item.file_deleted_at) {
              File deleted {{ day(item.file_deleted_at) | isoDate }}
            } @else {
              No stored file
            }
          </dd>
        </div>
      </dl>
      <div class="actions">
        @if (item.file_stored) {
          <a class="button" [href]="data.fileUrl" [attr.aria-label]="'Download ' + item.file_name" download>Download</a>
          <button type="button" [attr.aria-label]="'Delete the stored file of ' + item.file_name" (click)="ref.close('delete')">
            Delete file
          </button>
        }
        @if (item.status === 'active') {
          <button type="button" [attr.aria-label]="'Undo the import of ' + item.file_name" (click)="ref.close('undo')">
            Undo
          </button>
        }
      </div>
    </div>
  `,
})
export class HistoryDetail {
  protected readonly data = inject<HistoryDetailData>(DIALOG_DATA);
  protected readonly ref = inject<DialogRef<HistoryAction | undefined>>(DialogRef);
  protected readonly item = this.data.item;

  protected day(iso: string): string {
    return localDay(iso);
  }

  // " (12 kB)" for a stored file whose size is known.
  protected size(): string {
    let n = this.item.file_size;
    if (n === null) return '';
    let i = 0;
    while (n >= 1000 && i < BYTES.length - 1) {
      n /= 1000;
      i++;
    }
    return ` (${i === 0 ? n : n.toFixed(1)} ${BYTES[i]})`;
  }
}
