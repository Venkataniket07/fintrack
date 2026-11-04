import { ChangeDetectionStrategy, Component } from '@angular/core';
import { DialogFrame } from '../../shared/dialog-frame';
import { SessionLimitsForm } from './session-limits';

// Opened from the Limits row of Settings.
@Component({
  selector: 'app-limits-dialog',
  imports: [DialogFrame, SessionLimitsForm],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <app-dialog-frame title="Session limits">
      <app-session-limits />
    </app-dialog-frame>
  `,
})
export class LimitsDialog {}
