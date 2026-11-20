import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { AuthService, authFailure } from '../../auth.service';
import { SessionLimits } from '../../models/settings';
import { SettingsService } from '../../settings.service';
import { LoadFailure } from '../../shared/load-failure';

const MINUTE = 60;
const HOUR = 3600;

// The idle and absolute session limits, in the units a person thinks in. The ranges are the API's.
@Component({
  imports: [LoadFailure],
  selector: 'app-session-limits',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './session-limits.scss',
  templateUrl: './session-limits.html',
})
export class SessionLimitsForm {
  private readonly svc = inject(SettingsService);
  private readonly auth = inject(AuthService);
  private readonly idle = viewChild<ElementRef<HTMLInputElement>>('idle');
  private readonly limit = viewChild<ElementRef<HTMLInputElement>>('limit');

  protected readonly limits = signal<SessionLimits | null>(null);
  protected readonly loadFailed = signal(false);
  protected readonly error = signal('');
  protected readonly done = signal(false);
  protected readonly busy = signal(false);
  // The session ended under the save: the fields still hold what was typed, and Retry sends it once more.
  protected readonly unsaved = signal(false);

  constructor() {
    this.load();
  }

  protected load() {
    this.loadFailed.set(false);
    this.svc.sessionLimits().subscribe({
      next: (l) => this.limits.set(l),
      error: () => this.loadFailed.set(true),
    });
  }

  protected submit(event: Event) {
    event.preventDefault();
    this.save();
  }

  protected save() {
    const l = this.limits();
    const idleInput = this.idle()?.nativeElement;
    const limitInput = this.limit()?.nativeElement;
    if (!l || !idleInput || !limitInput || this.busy()) return;
    this.done.set(false);
    this.unsaved.set(false);
    const minutes = Number(idleInput.value);
    const hours = Number(limitInput.value);
    if (!within(minutes, l.idle_min / MINUTE, l.idle_max / MINUTE)) {
      this.error.set(`The idle limit must be ${l.idle_min / MINUTE} to ${l.idle_max / MINUTE} minutes.`);
      idleInput.focus();
      return;
    }
    if (!within(hours, l.max_min / HOUR, l.max_max / HOUR)) {
      this.error.set(`The absolute limit must be ${l.max_min / HOUR} to ${l.max_max / HOUR} hours.`);
      limitInput.focus();
      return;
    }
    this.busy.set(true);
    this.error.set('');
    this.svc.saveSessionLimits(minutes * MINUTE, hours * HOUR).subscribe({
      next: (saved) => {
        this.busy.set(false);
        this.limits.set(saved);
        this.done.set(true);
        // This tab times itself by the idle limit the status reports.
        this.auth.refresh().subscribe({ error: () => undefined });
      },
      error: (e: unknown) => {
        this.busy.set(false);
        if (e instanceof HttpErrorResponse && e.status === 401) {
          this.error.set('Not saved');
          this.unsaved.set(true);
          return;
        }
        this.error.set(authFailure(e, 'Could not save the session limits. Try again.').message);
      },
    });
  }
}

function within(value: number, min: number, max: number): boolean {
  return Number.isInteger(value) && value >= min && value <= max;
}
