import { ChangeDetectionStrategy, Component, inject, output, signal } from '@angular/core';
import { RouterLink, RouterLinkActive } from '@angular/router';
import { NAV, NAV_SETUP } from './app.routes';
import { ApiStatus } from './shared/api-status';
import { Icon } from './shared/icon';
import { WaitingService, waitingFor } from './waiting.service';

// The 64px rail from 760px up: icons only, with the name in a tooltip on hover and on keyboard focus. Below that the
// bottom bar and the More sheet take over.
@Component({
  selector: 'app-rail',
  imports: [RouterLink, RouterLinkActive, Icon, ApiStatus],
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: {
    '[class.tips-off]': 'tipsOff()',
    '(keydown.escape)': 'tipsOff.set(true)',
    '(pointerover)': 'tipsOff.set(false)',
    '(focusin)': 'tipsOff.set(false)',
  },
  styles: `
    :host {
      grid-area: rail;
      position: sticky;
      top: 0;
      z-index: 6;
      box-sizing: border-box;
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 12px;
      height: 100vh;
      padding: 12px 0;
      background: var(--ft-surface-canvas);
      border-right: 1px solid var(--ft-line);
    }

    nav,
    .foot {
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 4px;
    }

    .foot {
      margin-top: auto;
    }

    .mark {
      display: grid;
      place-items: center;
      width: 36px;
      height: 36px;
      border-radius: var(--ft-r-control);
      background: var(--ft-action);
      color: var(--ft-action-on);
      font-size: var(--ft-fs-section);
      font-weight: 600;
      text-decoration: none;
    }

    .sep {
      width: 28px;
      height: 1px;
      margin: 6px 0;
      background: var(--ft-line);
    }

    .ri {
      position: relative;
      display: grid;
      place-items: center;
      width: 44px;
      height: 44px;
      min-height: 44px;
      padding: 0;
      border: 0;
      border-radius: var(--ft-r-control);
      background: transparent;
      color: var(--ft-text-2);
      text-decoration: none;
      cursor: pointer;
      transition: background-color var(--ft-dur-fast);

      &:hover {
        background: var(--ft-surface-2);
        color: var(--ft-text-1);
      }

      &.active {
        background: var(--ft-action-tint);
        color: var(--ft-action);
      }

      &:hover .tip,
      &:focus-visible .tip {
        opacity: 1;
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
      line-height: var(--ft-type-label-line);
      box-shadow: var(--ft-shadow-overlay);
      opacity: 0;
      pointer-events: none;
    }

    :host(.tips-off) .tip {
      display: none;
    }

    // The suggestions that wait on a page.
    .cnt {
      position: absolute;
      top: 1px;
      right: 0;
      min-width: 18px;
      padding: 0 5px;
      box-sizing: border-box;
      border-radius: var(--ft-r-pill);
      background: var(--ft-action);
      color: var(--ft-action-on);
      font-size: var(--ft-type-small-size);
      font-weight: 600;
      line-height: 18px;
      text-align: center;
    }

    // A short window (a phone turned sideways) scrolls the rail; its tooltips are clipped there.
    @media (max-height: 640px) {
      :host {
        overflow-y: auto;
      }
    }
  `,
  template: `
    <a class="mark" routerLink="/" aria-label="FinTrack, Overview">&#8377;</a>
    <nav aria-label="Main">
      @for (item of main; track item.path) {
        <a
          class="ri"
          [routerLink]="'/' + item.path"
          routerLinkActive="active"
          ariaCurrentWhenActive="page"
        >
          <app-icon [name]="item.icon" />
          <span class="sr-only">{{ item.label }}</span>
          @if (waitingOn(item.path); as n) {
            <span class="cnt" aria-hidden="true">{{ n }}</span>
            <span class="sr-only"> waiting for a decision</span>
          }
          <span class="tip" aria-hidden="true">{{ item.label }}</span>
        </a>
      }
      <span class="sep" aria-hidden="true"></span>
      @for (item of setup; track item.path) {
        <a
          class="ri"
          [routerLink]="'/' + item.path"
          routerLinkActive="active"
          ariaCurrentWhenActive="page"
        >
          <app-icon [name]="item.icon" />
          <span class="sr-only">{{ item.label }}</span>
          <span class="tip" aria-hidden="true">{{ item.label }}</span>
        </a>
      }
    </nav>
    <div class="foot">
      <app-api-status [compact]="true" />
      <button #gear type="button" class="ri" aria-label="Settings" (click)="settings.emit(gear)">
        <app-icon name="gear" />
        <span class="tip" aria-hidden="true">Settings</span>
      </button>
    </div>
  `,
})
export class Rail {
  protected readonly main = NAV;
  protected readonly setup = NAV_SETUP;
  private readonly counts = inject(WaitingService).counts;
  protected readonly tipsOff = signal(false); // Escape hides a tooltip until the pointer or focus moves

  /** The Settings button, so focus can go back to it when the popup closes. */
  readonly settings = output<HTMLElement>();

  protected waitingOn(path: string): number {
    return waitingFor(this.counts(), path);
  }
}
