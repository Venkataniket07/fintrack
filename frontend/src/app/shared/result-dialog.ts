import { Dialog, DialogRef, DIALOG_DATA } from '@angular/cdk/dialog';
import { ChangeDetectionStrategy, Component, Injectable, inject } from '@angular/core';
import { Router } from '@angular/router';
import { Icon } from './icon';
import { Stepper } from './stepper';

export interface Result {
  // Something was found or done; false for "nothing new". The icon says it too, but the title always does in words.
  found: boolean;
  title: string;
  body: string;
  goTo?: { label: string; path: string };
  // Where to take back what was just done, when it can be.
  undo?: { label: string; path: string };
  // For the answer that ends a task of several steps.
  steps?: { names: string[]; current: number };
}

// The answer to a button such as "Find transfers": what was found, or that nothing new was. It is a popup and
// not a line on the page, and the button waits for no spinner because the answer comes with the response.
@Injectable({ providedIn: 'root' })
export class ResultService {
  private readonly dialogs = inject(Dialog);

  show(result: Result) {
    this.dialogs.open(ResultDialog, {
      role: 'alertdialog',
      panelClass: 'ft-dialog',
      backdropClass: 'ft-dialog-backdrop',
      ariaLabelledBy: 'result-title',
      ariaDescribedBy: 'result-body',
      data: result,
    });
  }
}

@Component({
  selector: 'app-result-dialog',
  imports: [Icon, Stepper],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styles: `
    :host {
      display: grid;
      gap: 8px;
      justify-items: start;
      box-sizing: border-box;
      width: min(460px, calc(100vw - 32px));
      padding: 26px 24px 22px;
    }
    .icon {
      display: grid;
      place-items: center;
      width: 40px;
      height: 40px;
      margin-bottom: 6px;
      border-radius: 50%;
      background: var(--ft-raised);
      color: var(--ft-text-2);
    }
    .icon.found {
      color: var(--ft-healthy);
    }
    h2 {
      margin: 0;
      font-size: var(--ft-fs-title);
      line-height: var(--ft-lh-title);
    }
    p {
      margin: 0;
      color: var(--ft-text-2);
    }
    .actions {
      flex-wrap: wrap;
      margin-top: 14px;
    }
    app-stepper {
      margin-bottom: 8px;
    }
  `,
  template: `
    @if (result.steps; as s) {
      <app-stepper [names]="s.names" [current]="s.current" />
    }
    <span class="icon" [class.found]="result.found" aria-hidden="true">
      <app-icon [name]="result.found ? 'check' : 'minus'" />
    </span>
    <h2 id="result-title">{{ result.title }}</h2>
    <p id="result-body">{{ result.body }}</p>
    <div class="actions">
      @if (result.goTo; as go) {
        <button type="button" class="primary" (click)="show(go.path)">{{ go.label }}</button>
      }
      @if (result.undo; as undo) {
        <button type="button" (click)="show(undo.path)">{{ undo.label }}</button>
      }
      <button type="button" (click)="ref.close()">Close</button>
    </div>
  `,
})
export class ResultDialog {
  protected readonly result = inject<Result>(DIALOG_DATA);
  protected readonly ref = inject(DialogRef);
  private readonly router = inject(Router);

  protected show(path: string) {
    this.ref.close();
    void this.router.navigateByUrl(path);
  }
}
