import { ChangeDetectionStrategy, Component, input, output } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Icon, IconName } from './icon';

// What a screen shows when it has no data: say what is missing and what to do next. The action is a
// link when `actionLink` is set, otherwise a button that emits `action`; with no label there is none.
@Component({
  selector: 'app-empty-state',
  imports: [Icon, RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styles: `
    :host {
      display: flex;
      flex-direction: column;
      align-items: flex-start;
      gap: 12px;
      padding: 24px;
      border: 1px solid var(--ft-border);
      border-radius: 12px;
      background: var(--ft-card);
    }
    app-icon {
      width: 32px;
      height: 32px;
      color: var(--ft-text-2);
    }
    h2 {
      margin: 0;
      font-size: var(--ft-fs-section);
    }
    p {
      margin: 0;
      max-width: 64ch;
      color: var(--ft-text-2);
    }
    a,
    button {
      display: inline-flex;
      align-items: center;
      min-height: 36px;
      padding: 0 16px;
      border: 1px solid var(--ft-accent);
      border-radius: var(--ft-radius-control);
      background: var(--ft-accent);
      color: var(--ft-on-accent);
      font: inherit;
      font-weight: 500;
      text-decoration: none;
      cursor: pointer;
    }
    a:hover,
    button:hover {
      border-color: var(--ft-accent-hover);
      background: var(--ft-accent-hover);
    }
    .secondary {
      border-color: var(--ft-control);
      background: transparent;
      color: var(--ft-text);
    }
    .secondary:hover {
      border-color: var(--ft-control);
      background: var(--ft-raised);
    }
  `,
  template: `
    @if (icon(); as name) {
      <app-icon [name]="name" />
    }
    <h2>{{ heading() }}</h2>
    @if (message(); as text) {
      <p>{{ text }}</p>
    }
    @if (actionLabel(); as label) {
      @if (actionLink(); as link) {
        <a [routerLink]="link" [class.secondary]="secondary()">{{ label }}</a>
      } @else {
        <button type="button" [class.secondary]="secondary()" (click)="action.emit()">{{ label }}</button>
      }
    }
  `,
})
export class EmptyState {
  readonly heading = input.required<string>();
  readonly message = input<string>();
  readonly icon = input<IconName>();
  readonly actionLabel = input<string>();
  // True when the view already has its primary button elsewhere, as Transfers does in its header.
  readonly secondary = input(false);
  readonly actionLink = input<string>();
  readonly action = output<void>();
}
