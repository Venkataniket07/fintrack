import { ChangeDetectionStrategy, Component } from '@angular/core';
import { DialogFrame } from '../../shared/dialog-frame';
import { RecoveryCodeForm } from './recovery-code';

// Opened from the Recovery code row of Settings; turning it on shows the code here, once.
@Component({
  selector: 'app-recovery-dialog',
  imports: [DialogFrame, RecoveryCodeForm],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <app-dialog-frame title="Recovery code">
      <app-recovery-code />
    </app-dialog-frame>
  `,
})
export class RecoveryDialog {}
