import { DialogConfig, DialogRef } from '@angular/cdk/dialog';
import { ChangeDetectionStrategy, Component, inject, input } from '@angular/core';
import { Icon } from './icon';

// What every form and information popup opens with. Under 640 px the stylesheet turns the `ft-sheet` panel into a
// bottom sheet. A caller adds its own `restoreFocus` (the button that opened it) and `data`.
export const FRAME_CONFIG: Pick<DialogConfig, 'panelClass' | 'backdropClass' | 'ariaLabelledBy'> = {
  panelClass: ['ft-dialog', 'ft-sheet'],
  backdropClass: 'ft-dialog-backdrop',
  ariaLabelledBy: 'dialog-frame-title',
};

// The title row and the Close button of a popup; the popup's own content goes inside.
@Component({
  selector: 'app-dialog-frame',
  imports: [Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[class.wide]': 'wide()' },
  styles: `
    :host {
      display: block;
      width: min(520px, calc(100vw - 32px));
    }
    :host(.wide) {
      width: min(800px, calc(100vw - 32px));
    }
    header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 16px 16px 0 24px;
    }
    h2 {
      margin: 0;
      font-size: var(--ft-fs-title);
      line-height: var(--ft-lh-title);
    }
    .close {
      width: 40px;
      padding: 0;
      justify-content: center;
      border-color: transparent;
    }
    .body {
      padding: 12px 24px 24px;
    }
    @media (max-width: 640px) {
      :host,
      :host(.wide) {
        width: 100vw;
      }
    }
  `,
  template: `
    <header>
      <h2 id="dialog-frame-title">{{ title() }}</h2>
      <button type="button" class="close" aria-label="Close" (click)="ref.close()">
        <app-icon name="close" />
      </button>
    </header>
    <div class="body"><ng-content /></div>
  `,
})
export class DialogFrame {
  readonly title = input.required<string>();
  // For a popup that has a list of areas beside its content.
  readonly wide = input(false);
  protected readonly ref = inject(DialogRef);
}
