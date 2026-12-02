import { DialogRef } from '@angular/cdk/dialog';
import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { RouterLink, RouterLinkActive } from '@angular/router';
import { NAV, NAV_SETUP } from './app.routes';
import { ApiStatus } from './shared/api-status';
import { Icon } from './shared/icon';
import { WaitingService, waitingFor } from './waiting.service';

/** What the sheet asks the shell to do once it has closed. */
export type SheetAction = 'import' | 'settings' | 'logout';

// The pages the bottom bar has no room for, and the account actions, as a bottom sheet on a phone.
export const MORE_PAGES = [...NAV.slice(2), ...NAV_SETUP.filter((i) => i.path !== 'rules')];

@Component({
  selector: 'app-nav-sheet',
  imports: [RouterLink, RouterLinkActive, Icon, ApiStatus],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styles: `
    :host {
      display: block;
      box-sizing: border-box;
      width: min(420px, 100vw);
      max-height: 85dvh;
      overflow-y: auto;
      padding: 8px 16px 16px;
    }

    .grab {
      width: 36px;
      height: 4px;
      margin: 0 auto 8px;
      border-radius: 2px;
      background: var(--ft-edge);
    }

    h2 {
      margin: 0 0 4px;
      font-size: var(--ft-type-section-size);
      line-height: var(--ft-type-section-line);
    }

    ul {
      margin: 0;
      padding: 0;
      list-style: none;
    }

    hr {
      margin: 6px 0;
      border: 0;
      border-top: 1px solid var(--ft-line);
    }

    a,
    button.item {
      display: flex;
      align-items: center;
      gap: 14px;
      width: 100%;
      min-height: 48px;
      padding: 0 8px;
      border: 0;
      border-radius: var(--ft-r-control);
      background: transparent;
      color: var(--ft-text-1);
      font: inherit;
      text-align: left;
      text-decoration: none;
      cursor: pointer;

      app-icon {
        color: var(--ft-text-2);
      }

      &:hover {
        background: var(--ft-surface-3);
      }

      &[aria-current='page'] {
        background: var(--ft-action-tint);

        app-icon {
          color: var(--ft-action);
        }
      }
    }

    .cnt {
      margin-left: auto;
      min-width: 22px;
      padding: 0 7px;
      border-radius: var(--ft-r-pill);
      background: var(--ft-surface-3);
      font-size: var(--ft-type-label-size);
      line-height: 22px;
      text-align: center;
    }

    app-api-status {
      display: block;
      margin-top: 8px;
    }
  `,
  template: `
    <div class="grab" aria-hidden="true"></div>
    <h2>More</h2>
    <ul>
      @for (item of pages; track item.path) {
        <li>
          <a
            [routerLink]="'/' + item.path"
            routerLinkActive
            ariaCurrentWhenActive="page"
            (click)="ref.close()"
          >
            <app-icon [name]="item.icon" />
            <span>{{ item.label }}</span>
            @if (waiting(item.path); as n) {
              <span class="cnt">{{ n }}</span>
              <span class="sr-only"> waiting for a decision</span>
            }
          </a>
        </li>
      }
    </ul>
    <hr />
    <ul>
      <li>
        <button type="button" class="item" (click)="ref.close('import')">
          <app-icon name="upload" />
          <span>Import statement</span>
        </button>
      </li>
      <li>
        <button type="button" class="item" (click)="ref.close('settings')">
          <app-icon name="gear" />
          <span>Settings</span>
        </button>
      </li>
      <li>
        <button type="button" class="item" (click)="ref.close('logout')">
          <app-icon name="lock" />
          <span>Log out</span>
        </button>
      </li>
    </ul>
    <app-api-status />
  `,
})
export class NavSheet {
  protected readonly ref = inject<DialogRef<SheetAction | undefined>>(DialogRef);
  protected readonly pages = MORE_PAGES;
  private readonly counts = inject(WaitingService).counts;

  protected waiting(path: string): number {
    return waitingFor(this.counts(), path);
  }
}
