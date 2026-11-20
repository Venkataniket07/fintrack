import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { authFailure } from '../../auth.service';
import { RecoveryState } from '../../models/settings';
import { SettingsService } from '../../settings.service';
import { formatIsoDate, localDay } from '../../shared/date';
import { LoadFailure } from '../../shared/load-failure';

// The optional recovery code. Turning it on shows the code once; it is held here only until it is
// stored and is never kept anywhere else.
@Component({
  imports: [LoadFailure],
  selector: 'app-recovery-code',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './recovery-code.scss',
  templateUrl: './recovery-code.html',
})
export class RecoveryCodeForm {
  private readonly svc = inject(SettingsService);
  private readonly password = viewChild<ElementRef<HTMLInputElement>>('password');
  private timer: ReturnType<typeof setTimeout> | undefined;

  protected readonly state = signal<RecoveryState | null>(null);
  protected readonly loadFailed = signal(false);
  protected readonly code = signal('');
  protected readonly error = signal('');
  protected readonly busy = signal(false);
  // True while the server asks for a wait after too many wrong passwords.
  protected readonly waiting = signal(false);
  // The session ended under the change: Retry sends the same request once more.
  protected readonly unsaved = signal<'on' | 'off' | null>(null);

  constructor() {
    this.load();
    inject(DestroyRef).onDestroy(() => clearTimeout(this.timer));
  }

  protected load() {
    this.loadFailed.set(false);
    this.svc.recovery().subscribe({
      next: (s) => this.state.set(s),
      error: () => this.loadFailed.set(true),
    });
  }

  protected madeOn(created: string | null): string {
    return formatIsoDate(created ? localDay(created) : created);
  }

  protected submit(event: Event) {
    event.preventDefault();
    this.turnOn();
  }

  protected retry() {
    if (this.unsaved() === 'off') this.turnOff();
    else this.turnOn();
  }

  protected turnOn() {
    const input = this.password()?.nativeElement;
    if (!input || this.busy() || this.waiting()) return;
    this.unsaved.set(null);
    if (!input.value) {
      this.error.set('Enter your current password.');
      input.focus();
      return;
    }
    this.busy.set(true);
    this.error.set('');
    this.svc.turnOnRecovery(input.value).subscribe({
      next: (code) => {
        this.busy.set(false);
        this.code.set(code);
        this.state.set({ on: true, created_at: null });
        this.svc.recovery().subscribe({ next: (s) => this.state.set(s), error: () => undefined });
      },
      error: (e: unknown) => {
        this.busy.set(false);
        if (e instanceof HttpErrorResponse && e.status === 401) {
          this.error.set('Not saved');
          this.unsaved.set('on');
          return;
        }
        const f = authFailure(e, 'Could not turn the recovery code on. Try again.');
        this.error.set(f.message);
        if (e instanceof HttpErrorResponse && e.status === 403) {
          input.value = '';
          input.focus();
        }
        if (f.wait > 0) {
          this.waiting.set(true);
          this.timer = setTimeout(() => this.waiting.set(false), f.wait * 1000);
        }
      },
    });
  }

  protected turnOff() {
    if (this.busy()) return;
    this.unsaved.set(null);
    this.busy.set(true);
    this.error.set('');
    this.svc.turnOffRecovery().subscribe({
      next: () => {
        this.busy.set(false);
        this.state.set({ on: false, created_at: null });
      },
      error: (e: unknown) => {
        this.busy.set(false);
        if (e instanceof HttpErrorResponse && e.status === 401) {
          this.error.set('Not saved');
          this.unsaved.set('off');
          return;
        }
        this.error.set(authFailure(e, 'Could not turn the recovery code off. Try again.').message);
      },
    });
  }

  protected stored() {
    this.code.set('');
  }
}
