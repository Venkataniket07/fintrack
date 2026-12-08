import { LiveAnnouncer } from '@angular/cdk/a11y';
import { Dialog } from '@angular/cdk/dialog';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  Injector,
  afterNextRender,
  computed,
  effect,
  inject,
  output,
  signal,
  untracked,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { AuthService } from './auth.service';
import { SessionClock } from './session-clock';
import { Icon } from './shared/icon';

const IDLE_WARNING_SECONDS = 120;
// A request restarts the count a minute short of the limit (see SessionClock), so at a short limit the warning
// waits for half the visible time; at five minutes or more it is the two minutes it always was.
const WRITE_LAG_SECONDS = 60;
const SESSION_WARNING_SECONDS = 600;

function clockText(seconds: number): string {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
}

// The time actually left, as it is said: a warning that opens at 30 seconds must not say "1 minute".
function saidTime(seconds: number): string {
  if (seconds >= 90) return `${Math.round(seconds / 60)} minutes`;
  if (seconds >= 60) return '1 minute';
  return `${seconds} second${seconds === 1 ? '' : 's'}`;
}

// What a screen reader hears. It is spoken only at these points: a count read out every second would be noise.
// At zero the server may still hold the session (this tab only counts), so it says that and not "in 0 seconds".
function spokenAt(mode: 'idle' | 'session', point: number, left: number): string {
  if (mode === 'session') {
    return left <= 0
      ? 'Your session has reached its time limit. Log in again to go on.'
      : 'Your session reaches its time limit in 10 minutes. Save your work.';
  }
  return left <= 0
    ? 'Your session may have ended. Press Stay logged in to check.'
    : `You will be logged out in ${saidTime(left)}.`;
}

// Warns before the shared session ends. The count only reads this tab's clock; the one request it ever makes is
// the person pressing "Stay logged in", so a tab left alone never keeps itself logged in.
@Component({
  selector: 'app-session-warning',
  imports: [Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './session-warning.scss',
  templateUrl: './session-warning.html',
})
export class SessionWarning {
  private readonly auth = inject(AuthService);
  private readonly clock = inject(SessionClock);
  private readonly injector = inject(Injector);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly dialog = inject(Dialog);
  private readonly announcer = inject(LiveAnnouncer);

  readonly logoutNow = output();
  // The server had already ended the session when "Stay logged in" asked.
  readonly expired = output();

  // The clock is not a signal; this makes the count read it again each second.
  private readonly tick = signal(0);
  private readonly noted = signal(false);
  protected readonly staying = signal(false);
  protected readonly spoken = signal('');

  private readonly idleLeft = computed(() => {
    this.tick();
    return this.auth.loggedIn() ? this.clock.idleSecondsLeft() : null;
  });
  private readonly sessionLeft = computed(() => {
    this.tick();
    return this.auth.loggedIn() ? this.clock.sessionSecondsLeft() : null;
  });

  protected readonly mode = computed<'idle' | 'session' | null>(() => {
    const idle = this.idleLeft();
    const total = this.sessionLeft();
    if (idle !== null && idle <= this.idleWarning() && (total === null || idle <= total)) {
      return 'idle';
    }
    if (total !== null && total <= SESSION_WARNING_SECONDS && !this.noted()) return 'session';
    return null;
  });

  private idleWarning(): number {
    const limit = this.clock.idleLimitSeconds();
    return limit === null ? IDLE_WARNING_SECONDS : Math.min(IDLE_WARNING_SECONDS, Math.floor((limit - WRITE_LAG_SECONDS) / 2));
  }

  // The count has reached zero: this tab cannot tell whether the server has ended the session yet.
  protected readonly over = computed(() => {
    const seconds = this.mode() === 'idle' ? this.idleLeft() : this.sessionLeft();
    return seconds !== null && seconds <= 0;
  });

  protected readonly left = computed(() => {
    const seconds = this.mode() === 'idle' ? this.idleLeft() : this.sessionLeft();
    return seconds === null ? '' : clockText(seconds);
  });

  private spokenKey: string | null = null;
  private returnTo: HTMLElement | null = null;
  private holdsFocus = false;

  constructor() {
    const every = setInterval(() => this.tick.update((n) => n + 1), 1000);
    inject(DestroyRef).onDestroy(() => clearInterval(every));

    effect(() => {
      const mode = this.mode();
      const left = mode === 'idle' ? this.idleLeft() : this.sessionLeft();
      const point =
        mode === 'idle' && left !== null
          ? left <= 0
            ? 0.5
            : left <= 10
              ? 10
              : left <= 60
                ? 60
                : 120
          : mode === 'session' && left !== null && left <= 0
            ? 0.5
            : 0;
      untracked(() => this.speak(mode, point, left ?? 0));
    });
    effect(() => {
      const shown = this.mode() !== null;
      untracked(() => this.focusWhen(shown));
    });
    // A warning that came up under a dialog took no focus then; it takes it when the dialog is gone.
    this.dialog.afterAllClosed
      .pipe(takeUntilDestroyed())
      .subscribe(() => this.focusWhen(untracked(() => this.mode() !== null)));
  }

  protected stay() {
    if (this.staying()) return;
    this.staying.set(true);
    this.auth.refresh().subscribe({
      next: (s) => {
        this.staying.set(false);
        if (s.logged_in) this.auth.active();
        else this.expired.emit();
        this.tick.update((n) => n + 1);
      },
      error: () => this.staying.set(false),
    });
  }

  protected putAway() {
    this.noted.set(true);
  }

  private speak(mode: 'idle' | 'session' | null, point: number, left: number) {
    const key = mode === null ? null : `${mode}${point}`;
    if (key === this.spokenKey) return;
    this.spokenKey = key;
    const text = mode === null ? '' : spokenAt(mode, point, left);
    this.spoken.set(text);
    // An open dialog makes the CDK hide the page, this live region with it, from a screen reader. The announcer's
    // element is kept out of that, and the warning itself cannot be reached until the dialog is closed.
    if (text && this.dialog.openDialogs.length > 0) {
      void this.announcer.announce(`${text} Close this dialog first.`, 'polite');
    } else if (!text) {
      this.announcer.clear(); // the announcer keeps its last line until the next one; a gone warning must not be readable
    }
  }

  // The warning takes focus so the keyboard can answer it at once, unless a dialog or the transaction details have
  // it: they keep it, and the screen reader still hears the warning. What it gives back is only what it took, and
  // only if focus is still on it or nowhere (a person who moved on keeps where they are).
  private focusWhen(shown: boolean) {
    if (shown && !this.holdsFocus) {
      if (this.otherOwnsFocus()) return;
      this.holdsFocus = true;
      this.returnTo = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      afterNextRender(() => this.host.nativeElement.querySelector('button')?.focus(), {
        injector: this.injector,
      });
    } else if (!shown && this.holdsFocus) {
      const here = document.activeElement;
      const unmoved = !here || here === document.body || this.host.nativeElement.contains(here);
      if (unmoved && this.returnTo?.isConnected && !this.otherOwnsFocus()) this.returnTo.focus();
      this.returnTo = null;
      this.holdsFocus = false;
    }
  }

  private otherOwnsFocus(): boolean {
    const here = document.activeElement;
    return (
      this.dialog.openDialogs.length > 0 ||
      (here instanceof Element && here.closest('[data-focus-owner]') !== null)
    );
  }
}
