import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { Icon } from './icon';

// Something to notice before going on: an icon, a bold lead and what follows from it. Buttons and links go inside.
@Component({
  selector: 'app-callout',
  imports: [Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[attr.data-tone]': 'tone()', '[attr.role]': 'role()' },
  styles: `
    :host {
      display: flex;
      gap: 10px;
      margin-bottom: 12px;
      padding: 12px 16px;
      border: 1px solid var(--ft-accent-edge);
      border-radius: var(--ft-radius-nested);
      background: var(--ft-accent-tint);
    }
    :host([data-tone='bad']) {
      border-color: var(--ft-expense);
      background: var(--ft-pill-neg-bg);
    }
    app-icon {
      flex: none;
    }
    .body {
      display: flex;
      flex: 1;
      flex-wrap: wrap;
      align-items: center;
      gap: 8px 12px;
      min-width: 0;
    }
  `,
  template: `
    <app-icon [name]="tone() === 'bad' ? 'alert' : 'info'" />
    <div class="body">
      <strong>{{ lead() }}</strong>
      <ng-content />
    </div>
  `,
})
export class Callout {
  readonly lead = input.required<string>();
  readonly tone = input<'info' | 'bad'>('info');
  protected readonly role = computed(() => (this.tone() === 'bad' ? 'alert' : 'note'));
}
