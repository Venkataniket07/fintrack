import { ChangeDetectionStrategy, Component, output } from '@angular/core';
import { RouterLink, RouterLinkActive } from '@angular/router';
import { NAV, NAV_SETUP } from '../app.routes';
import { Icon } from './icon';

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

    a {
      display: flex;
      align-items: center;
      gap: 12px;
      min-height: 40px;
      padding: 0 12px;
      border-radius: 8px;
      color: var(--ft-text-2);
      font-weight: 500;
      text-decoration: none;
      transition: background-color var(--ft-dur-fast);

      &:hover {
        background: var(--ft-raised);
        color: var(--ft-text);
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
    </nav>
  `,
})
export class NavLinks {
  protected readonly main = NAV;
  protected readonly setup = NAV_SETUP;
  readonly chosen = output<void>();
}
