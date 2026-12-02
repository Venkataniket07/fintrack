import {
  ChangeDetectionStrategy,
  Component,
  Injectable,
  computed,
  inject,
  signal,
} from '@angular/core';

const SHOWN_MS = 6_000;

export interface SnackbarUndo {
  run: () => void;
  // Said after the undo ran.
  done?: string;
}

interface Message {
  text: string;
  undo?: SnackbarUndo;
}

// The small note after a save. Only the newest message shows; it goes away by itself.
@Injectable({ providedIn: 'root' })
export class Snackbar {
  readonly current = signal<Message | null>(null);
  private timer: ReturnType<typeof setTimeout> | undefined;

  show(text: string, undo?: SnackbarUndo) {
    clearTimeout(this.timer);
    this.current.set({ text, undo });
    this.timer = setTimeout(() => this.current.set(null), SHOWN_MS);
  }

  undo() {
    const undo = this.current()?.undo;
    clearTimeout(this.timer);
    this.current.set(null);
    if (!undo) return;
    undo.run();
    if (undo.done) this.show(undo.done);
  }
}

// One in the shell. The status region is always there, because a screen reader only reads a region that
// already exists when its text changes.
@Component({
  selector: 'app-snackbar',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styles: `
    .snack {
      position: fixed;
      left: 16px;
      bottom: calc(16px + var(--ft-bar-h, 0px)); // above the bottom bar on a phone
      z-index: 1100;
      display: flex;
      align-items: center;
      gap: 12px;
      max-width: calc(100vw - 32px);
      padding: 10px 10px 10px 16px;
      border-radius: 14px;
      background: var(--ft-raised);
      color: var(--ft-text);
      box-shadow: 0 12px 40px rgb(0 0 0 / 60%);
    }
    .snack:empty {
      display: none;
    }
    button {
      min-height: 36px;
    }
  `,
  template: `
    <div class="snack" role="status">
      @for (m of shown(); track m) {
        <span>{{ m.text }}</span>
        @if (m.undo) {
          <button type="button" (click)="bar.undo()">Undo</button>
        }
      }
    </div>
  `,
})
export class SnackbarHost {
  protected readonly bar = inject(Snackbar);
  // Each message is its own object, tracked by identity, so the same words twice are a new node and are read again.
  protected readonly shown = computed(() => {
    const m = this.bar.current();
    return m ? [m] : [];
  });
}
