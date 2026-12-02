import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { HealthService } from '../health.service';

// Shows that the page is talking to the local API; pressing it asks again.
@Component({
  selector: 'app-api-status',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styles: `
    .api-status {
      display: grid;
      grid-template-columns: auto 1fr;
      column-gap: 8px;
      align-items: center;
      width: 100%;
      box-sizing: border-box;
      padding: 12px;
      border: 1px solid var(--ft-border);
      border-radius: 12px;
      background: var(--ft-card);
      color: var(--ft-text);
      font: inherit;
      font-size: var(--ft-fs-small);
      text-align: left;
      cursor: pointer;
    }

    .dot {
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: var(--ft-healthy);
    }

    .sub {
      grid-column: 2;
      color: var(--ft-text-2);
    }

    .down .dot {
      background: var(--ft-expense);
    }
  `,
  template: `
    <button
      type="button"
      class="api-status"
      [class.down]="health.status() === 'down'"
      [attr.aria-label]="'Local only API: ' + health.status() + '. Check the local API again'"
      (click)="health.check()"
    >
      <span class="dot" aria-hidden="true"></span>
      <span class="line">Local only</span>&ngsp;
      <span class="line sub" aria-live="polite">API: {{ health.status() }}</span>
    </button>
  `,
})
export class ApiStatus {
  protected readonly health = inject(HealthService);
}
