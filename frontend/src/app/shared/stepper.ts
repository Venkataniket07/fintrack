import { ChangeDetectionStrategy, Component, input } from '@angular/core';

// Where a task of several steps stands. It only shows progress; the steps are not controls.
@Component({
  selector: 'app-stepper',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styles: `
    :host {
      display: block;
    }
    ol {
      display: flex;
      flex-wrap: wrap;
      gap: 8px 20px;
      margin: 0;
      padding: 0;
      list-style: none;
      counter-reset: step;
    }
    li {
      display: flex;
      align-items: center;
      gap: 8px;
      color: var(--ft-muted);
      font-size: var(--ft-fs-small);
      counter-increment: step;
    }
    li::before {
      content: counter(step);
      display: grid;
      place-items: center;
      width: 20px;
      height: 20px;
      border: 1px solid var(--ft-border);
      border-radius: 50%;
    }
    li[aria-current] {
      color: var(--ft-text);
      font-weight: var(--ft-fw-medium);
    }
    li[aria-current]::before {
      border-color: var(--ft-text);
    }
  `,
  template: `
    <ol aria-label="Steps">
      @for (name of names(); track name) {
        <li [attr.aria-current]="$index === current() ? 'step' : null">{{ name }}</li>
      }
    </ol>
  `,
})
export class Stepper {
  readonly names = input.required<string[]>();
  readonly current = input.required<number>(); // counted from 0
}
