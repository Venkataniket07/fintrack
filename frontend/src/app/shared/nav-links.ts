import { Dialog } from '@angular/cdk/dialog';
import { ChangeDetectionStrategy, Component, inject, output } from '@angular/core';
import { RouterLink, RouterLinkActive } from '@angular/router';
import { NAV, NAV_SETUP } from '../app.routes';
import { WaitingService } from '../waiting.service';
import { Icon } from './icon';
import { ImportLauncher } from './open-import';
import { openSettings } from './open-settings';

// The sidebar's links, also shown in the menu sheet on narrow screens.
@Component({
  selector: 'app-nav-links',
  imports: [RouterLink, RouterLinkActive, Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styles: `
    :host {
      display: flex;
      flex-direction: column;
      gap: 2px;
    }

    nav {
      display: flex;
      flex-direction: column;
      gap: 2px;
    }

    .label {
      margin: 14px 0 2px;
      padding: 0 12px;
      color: var(--ft-muted);
      font-size: var(--ft-fs-small);
    }

    a,
    button {
      display: flex;
      align-items: center;
      gap: 12px;
      min-height: 40px;
      padding: 0 12px;
      border: 0;
      border-radius: 8px;
      background: transparent;
      font: inherit;
      text-align: left;
      color: var(--ft-text-2);
      font-weight: 500;
      text-decoration: none;
      transition: background-color var(--ft-dur-fast);

      &:hover {
        background: var(--ft-raised);
        color: var(--ft-text);
      }

      .cnt {
        margin-left: auto;
        min-width: 22px;
        padding: 0 7px;
        border-radius: 999px;
        background: var(--ft-selected);
        color: var(--ft-text);
        font-size: var(--ft-fs-small);
        line-height: 22px;
        text-align: center;
      }

      &.active {
        background: var(--ft-selected);
        color: var(--ft-text);

        app-icon {
          color: var(--ft-accent);
        }
      }
    }
  `,
  template: `
    <nav aria-label="Main">
      @for (item of main; track item.path) {
        <a
          [routerLink]="item.path"
          routerLinkActive="active"
          ariaCurrentWhenActive="page"
          (click)="chosen.emit()"
        >
          <app-icon [name]="item.icon" />
          <span>{{ item.label }}</span>
          @if (waiting(item.path); as n) {
            <span class="cnt">{{ n }}</span>
            <span class="sr-only"> waiting for a decision</span>
          }
        </a>
      }
    </nav>
    <div class="label" aria-hidden="true">Set up</div>
    <nav aria-label="Set up">
      @for (item of setup; track item.path) {
        <a
          [routerLink]="item.path"
          routerLinkActive="active"
          ariaCurrentWhenActive="page"
          (click)="chosen.emit()"
        >
          <app-icon [name]="item.icon" />
          <span>{{ item.label }}</span>
        </a>
      }
      <button type="button" (click)="importStatement($event)">
        <app-icon name="upload" />
        <span>Import a statement</span>
      </button>
      <button type="button" (click)="backUp($event)">
        <app-icon name="download" />
        <span>Back up now</span>
      </button>
    </nav>
  `,
})
export class NavLinks {
  protected readonly main = NAV;
  protected readonly setup = NAV_SETUP;
  readonly chosen = output<void>();
  private readonly counts = inject(WaitingService).counts;
  private readonly dialog = inject(Dialog);
  private readonly importer = inject(ImportLauncher);

  // Import is a popup over the page on screen, not a page of its own.
  protected importStatement(e: Event) {
    this.chosen.emit();
    void this.importer.open(e.currentTarget as HTMLElement);
  }

  // Backups live in the Settings popup, under Backup & data.
  protected backUp(e: Event) {
    this.chosen.emit();
    void openSettings(this.dialog, 'data', e.currentTarget as HTMLElement);
  }

  // How many suggestions wait on this page.
  protected waiting(path: string): number {
    const c = this.counts();
    return path === 'recurring' ? c.recurring : path === 'transfers' ? c.transfers : path === 'people' ? c.people : 0;
  }
}
