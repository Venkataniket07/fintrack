import { DialogRef } from '@angular/cdk/dialog';
import { Location } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  effect,
  inject,
  input,
  signal,
  viewChild,
} from '@angular/core';

export interface UnsavedGuard {
  asking: () => boolean;
  close: () => void;
  keep: () => void;
}

// Call it while a dialog with a form is being made. Escape, the backdrop, Close and Cancel then ask before they lose
// what was typed; closing with a result (the form was saved) does not.
export function guardUnsaved(dirty: () => boolean): UnsavedGuard {
  const ref = inject<DialogRef<unknown>>(DialogRef);
  const location = inject(Location);
  const asking = signal(false);
  let confirmed = false;
  let from: HTMLElement | null = null;
  // When opened with closeOnNavigation: false, Back triggers popstate here instead of detaching the overlay.
  const nav = location.subscribe(() => {
    ref.close();
  });
  inject(DestroyRef).onDestroy(() => nav.unsubscribe());
  ref.config.closePredicate = (result: unknown) => {
    // A detached overlay (Back was pressed) is already off the screen, so there is nothing left to ask on.
    if (result || confirmed || !ref.overlayRef.hasAttached() || !dirty()) return true;
    const here = document.activeElement;
    const panel = ref.overlayRef.overlayElement;
    if (here instanceof HTMLElement && panel.contains(here)) from = here;
    // After a backdrop click the CDK would pull focus to the first control, over the question's own.
    else panel.querySelector<HTMLElement>('.cdk-dialog-container')?.focus();
    asking.set(true);
    return false;
  };
  return {
    asking,
    close: () => {
      confirmed = true;
      ref.close();
    },
    keep: () => {
      asking.set(false);
      (
        from ?? ref.overlayRef.overlayElement.querySelector<HTMLElement>('.cdk-dialog-container')
      )?.focus();
    },
  };
}

@Component({
  selector: 'app-unsaved-ask',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: {
    '[style.display]': "guard().asking() ? 'block' : 'none'",
    '[style.flex-basis]': "'100%'",
  },
  styles: `
    div {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: flex-end;
      gap: 8px;
    }
    span {
      margin-right: auto;
    }
    .danger {
      border-color: var(--ft-expense);
      color: var(--ft-pill-neg-ink);
    }
  `,
  template: `
    @if (guard().asking()) {
      <div role="alert">
        <span>{{ question() }}</span>
        <button type="button" class="danger" (click)="guard().close()">{{ leave() }}</button>
        <button #stay type="button" (click)="guard().keep()">{{ keep() }}</button>
      </div>
    }
  `,
})
export class UnsavedAsk {
  readonly guard = input.required<UnsavedGuard>();
  readonly question = input('Close and lose what you typed?');
  readonly leave = input('Yes, close');
  readonly keep = input('Keep editing');
  private readonly stay = viewChild<ElementRef<HTMLButtonElement>>('stay');

  constructor() {
    effect(() => this.stay()?.nativeElement.focus());
  }
}
