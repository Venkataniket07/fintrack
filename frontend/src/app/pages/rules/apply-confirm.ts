import { DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';
import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { DialogFrame } from '../../shared/dialog-frame';

export interface ApplyConfirmData {
  changed: number;
  skipped: number;
  // The version the draft becomes; null when the rules already in use are applied again.
  version: number | null;
}

// The last question before stored transactions change. Closes with true to go on.
@Component({
  selector: 'app-apply-confirm',
  imports: [DialogFrame],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styles: `
    p {
      margin: 0;
    }
    ul {
      margin: 12px 0 0;
      padding-left: 20px;
      color: var(--ft-text-2);
    }
    .actions {
      display: flex;
      flex-wrap: wrap;
      justify-content: flex-end;
      gap: 8px;
      margin-top: 20px;
    }
  `,
  template: `
    <app-dialog-frame
      [title]="data.version === null ? 'Apply the rules in use?' : 'Apply the draft?'"
    >
      <p>
        {{ data.changed }} {{ data.changed === 1 ? 'transaction moves' : 'transactions move' }}
        @if (data.version === null) {
          onto the rules in use.
        } @else {
          onto version {{ data.version }}, which becomes the version in use.
        }
      </p>
      <ul>
        @if (data.skipped > 0) {
          <li>
            {{ data.skipped }} you set yourself
            {{ data.skipped === 1 ? 'stays as it is' : 'stay as they are' }}.
          </li>
        }
        <li>You can undo this in History. The last 20 applies can be undone.</li>
      </ul>
      <div class="actions">
        <button type="button" (click)="ref.close(false)">Cancel</button>
        <button type="button" class="primary" (click)="ref.close(true)">
          Apply to my transactions
        </button>
      </div>
    </app-dialog-frame>
  `,
})
export class ApplyConfirm {
  protected readonly data = inject<ApplyConfirmData>(DIALOG_DATA);
  protected readonly ref = inject<DialogRef<boolean>>(DialogRef);
}
