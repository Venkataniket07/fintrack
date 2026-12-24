import { DialogConfig, DialogRef } from '@angular/cdk/dialog';
import { ChangeDetectionStrategy, Component, ElementRef, afterNextRender, inject, input } from '@angular/core';
import { Icon } from './icon';

// What every form and information popup opens with. Under 640 px the stylesheet turns the `ft-sheet` panel into a
// bottom sheet. A caller adds its own `restoreFocus` (the button that opened it) and `data`.
export const FRAME_CONFIG: Pick<DialogConfig, 'panelClass' | 'backdropClass' | 'ariaLabelledBy' | 'ariaModal'> = {
  panelClass: ['ft-dialog', 'ft-sheet'],
  backdropClass: 'ft-dialog-backdrop',
  ariaLabelledBy: 'dialog-frame-title',
  // The CDK default is false, and the popup does block the page behind it.
  ariaModal: true,
};

// The title row and the Close button of a popup; the popup's own content goes inside. A popup opened over another
// can add a Back button before the title with the `frameBack` attribute.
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
    .ttl {
      display: flex;
      align-items: center;
      gap: 8px;
    }
    h2 {
      margin: 0;
      font-size: var(--ft-fs-title);
      line-height: var(--ft-lh-title);
    }
    // The title takes focus when the details open beside the list, to start a reader there; it is not a control.
    h2:focus {
      outline: none;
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
        width: 100%;
      }
    }
  `,
  template: `
    <header>
      <div class="ttl">
        <ng-content select="[frameBack]" />
        <h2 [id]="titleId">{{ title() }}</h2>
        <ng-content select="[frameInfo]" />
      </div>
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
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private static opened = 0;
  // The first popup keeps the shared id. One opened over it takes its own, or the container would be named by the title
  // underneath.
  protected readonly titleId =
    typeof document !== 'undefined' && document.getElementById('dialog-frame-title')
      ? `dialog-frame-title-${++DialogFrame.opened}`
      : 'dialog-frame-title';

  constructor() {
    afterNextRender(() => {
      if (this.titleId !== 'dialog-frame-title') {
        this.host.nativeElement.closest('[role="dialog"]')?.setAttribute('aria-labelledby', this.titleId);
      }
    });
  }
}
