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

// What a screen reader hears. It is spoken only at these points: a count read out every second would be noise.
function spokenAt(mode: 'idle' | 'session', point: number): string {
  if (mode === 'session')
    return 'Your session reaches its time limit in 10 minutes. Save your work.';
  const when = point === 120 ? '2 minutes' : point === 60 ? '1 minute' : '10 seconds';
  return `You will be logged out in ${when}.`;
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

  protected readonly left = computed(() => {
    const seconds = this.mode() === 'idle' ? this.idleLeft() : this.sessionLeft();
    return seconds === null ? '' : clockText(seconds);
  });

  private spokenKey: string | null = null;
  private returnTo: HTMLElement | null = null;

  constructor() {
    const every = setInterval(() => this.tick.update((n) => n + 1), 1000);
    inject(DestroyRef).onDestroy(() => clearInterval(every));

    effect(() => {
      const mode = this.mode();
      const left = mode === 'idle' ? this.idleLeft() : this.sessionLeft();
      const point =
        mode === 'idle' && left !== null ? (left <= 10 ? 10 : left <= 60 ? 60 : 120) : 0;
      untracked(() => this.speak(mode, point));
    });
    effect(() => {
      const shown = this.mode() !== null;
      untracked(() => this.focusWhen(shown));
    });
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

  private speak(mode: 'idle' | 'session' | null, point: number) {
    const key = mode === null ? null : `${mode}${point}`;
    if (key === this.spokenKey) return;
    this.spokenKey = key;
    this.spoken.set(mode === null ? '' : spokenAt(mode, point));
  }

  // The warning takes focus so the keyboard can answer it at once, and gives it back when it goes.
  private focusWhen(shown: boolean) {
    if (shown && this.returnTo === null) {
      this.returnTo = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      afterNextRender(() => this.host.nativeElement.querySelector('button')?.focus(), {
        injector: this.injector,
      });
    } else if (!shown && this.returnTo !== null) {
      if (this.returnTo.isConnected) this.returnTo.focus();
      this.returnTo = null;
    }
  }
}
