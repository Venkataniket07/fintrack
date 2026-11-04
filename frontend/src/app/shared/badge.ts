import { ChangeDetectionStrategy, Component, input } from '@angular/core';

export type BadgeTone =
  | 'neutral'
  | 'accent'
  | 'income'
  | 'expense'
  | 'healthy'
  | 'warn'
  | 'transfer'
  | 'cat-rent'
  | 'cat-insurance'
  | 'cat-groceries'
  | 'cat-food'
  | 'cat-shopping'
  | 'cat-transport'
  | 'cat-other';

// A small pill. The meaning is in the text; the tone only tints it.
@Component({
  selector: 'app-badge',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[attr.data-tone]': 'tone()', '[style.--tone]': '"var(--ft-" + tone() + ")"' },
  styles: `
    :host {
      display: inline-flex;
      align-items: center;
      padding: 2px 10px;
      border-radius: 999px;
      font-size: var(--ft-fs-small);
      font-weight: 500;
      line-height: 18px;
      white-space: nowrap;
      color: var(--tone);
      background: color-mix(in srgb, var(--tone) 14%, transparent);
    }
  `,
  template: '<ng-content />',
})
export class Badge {
  readonly tone = input<BadgeTone>('neutral');
}
