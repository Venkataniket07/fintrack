import { ChangeDetectionStrategy, Component, inject, input } from '@angular/core';
import { HealthService } from '../health.service';

// Shows that the page is talking to the local API; pressing it asks again. `compact` is the dot in the rail, with the
// words in its tooltip.
@Component({
  selector: 'app-api-status',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styles: `
    :host {
      display: contents;
    }

    .api-status {
      display: grid;
      grid-template-columns: auto 1fr;
      column-gap: 8px;
      align-items: center;
      width: 100%;
      box-sizing: border-box;
      padding: 12px;
      border: 1px solid var(--ft-line);
      border-radius: var(--ft-r-card);
      background: var(--ft-surface-1);
      color: var(--ft-text-1);
      font: inherit;
      font-size: var(--ft-fs-small);
      text-align: left;
      cursor: pointer;
    }

    .dot {
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: var(--ft-pos);
    }

    .sub {
      grid-column: 2;
      color: var(--ft-text-2);
    }

    .down .dot {
      background: var(--ft-neg);
    }

    .compact {
      display: grid;
      grid-template-columns: none;
      place-items: center;
      position: relative;
      width: 44px;
      height: 44px;
      padding: 0;
      border: 0;
      border-radius: var(--ft-r-control);
      background: transparent;

      &:hover {
        background: var(--ft-surface-2);
      }

      .dot {
        width: 9px;
        height: 9px;
      }
    }

    .tip {
      position: absolute;
      left: 54px;
      top: 50%;
      translate: 0 -50%;
      white-space: nowrap;
      padding: 6px 10px;
      border-radius: var(--ft-r-chip);
      background: var(--ft-surface-3);
      color: var(--ft-text-1);
      font-size: var(--ft-type-label-size);
      box-shadow: var(--ft-shadow-overlay);
      opacity: 0;
      pointer-events: none;
      z-index: 5;
    }

    .compact:hover .tip,
    .compact:focus-visible .tip {
      opacity: 1;
    }
  `,
  template: `
    <button
      type="button"
      class="api-status"
      [class.compact]="compact()"
      [class.down]="health.status() === 'down'"
      [attr.aria-label]="'Local only API: ' + health.status() + '. Check the local API again'"
      (click)="health.check()"
    >
      <span class="dot" aria-hidden="true"></span>
      @if (compact()) {
        <span class="tip" aria-hidden="true">Local only · API {{ health.status() }}</span>
      } @else {
        <span class="line">Local only</span>&ngsp;
        <span class="line sub" aria-live="polite">API: {{ health.status() }}</span>
      }
    </button>
  `,
})
export class ApiStatus {
  protected readonly health = inject(HealthService);
  readonly compact = input(false);
}
