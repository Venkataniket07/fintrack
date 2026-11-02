import { DialogRef } from '@angular/cdk/dialog';
import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { ApiStatus } from './shared/api-status';
import { NavLinks } from './shared/nav-links';

// The sidebar's content for screens too narrow to keep it open.
@Component({
  selector: 'app-nav-sheet',
  imports: [NavLinks, ApiStatus],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styles: `
    :host {
      display: flex;
      flex-direction: column;
      gap: 16px;
      box-sizing: border-box;
      width: min(360px, 100vw);
      max-height: 85vh;
      overflow-y: auto;
      padding: 12px;
    }
  `,
  template: `
    <app-nav-links (chosen)="ref.close()" />
    <app-api-status />
  `,
})
export class NavSheet {
  protected readonly ref = inject(DialogRef);
}
