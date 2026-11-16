import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  effect,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { AuthService, authFailure, safeNext } from '../../auth.service';

const MIN_LENGTH = 12;
const MAX_LENGTH = 256;

@Component({
  selector: 'app-login',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './auth-form.scss',
  templateUrl: './login.html',
})
export class Login {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly pw = viewChild<ElementRef<HTMLInputElement>>('pw');
  private readonly code = viewChild<ElementRef<HTMLInputElement>>('code');
  private readonly first = viewChild<ElementRef<HTMLInputElement>>('first');
  private readonly second = viewChild<ElementRef<HTMLInputElement>>('second');
  private timer: ReturnType<typeof setTimeout> | undefined;

  protected readonly error = signal('');
  protected readonly busy = signal(false);
  // True while the server asks for a wait. A wrong password and a wrong code share one count, so one wait.
  protected readonly waiting = signal(false);
  protected readonly recovering = signal(false);
  protected readonly recovered = signal(false);

  constructor() {
    // Whichever form is showing takes the focus, on first render and after each switch.
    effect(() => (this.pw() ?? this.code())?.nativeElement.focus());
    inject(DestroyRef).onDestroy(() => clearTimeout(this.timer));
  }

  protected submit(event: Event) {
    event.preventDefault();
    const input = this.pw()?.nativeElement;
    if (!input || this.busy() || this.waiting()) return;
    this.recovered.set(false);
    if (!input.value) {
      this.error.set('Enter the password.');
      return;
    }
    this.busy.set(true);
    this.error.set('');
    this.auth.login(input.value).subscribe({
      next: () => {
        input.value = '';
        this.router
          .navigateByUrl(safeNext(this.route.snapshot.queryParamMap.get('next')))
          .catch(() => this.error.set('Logged in, but the page could not open. Reload to continue.'))
          .finally(() => this.busy.set(false));
      },
      error: (e: unknown) => {
        input.value = '';
        input.focus();
        this.failed(e, 'Could not log in. Try again.');
      },
    });
  }

  protected showRecovery() {
    this.error.set('');
    this.recovered.set(false);
    this.recovering.set(true);
  }

  protected showLogin() {
    this.error.set('');
    this.recovering.set(false);
  }

  protected recover(event: Event) {
    event.preventDefault();
    const code = this.code()?.nativeElement;
    const first = this.first()?.nativeElement;
    const second = this.second()?.nativeElement;
    if (!code || !first || !second || this.busy() || this.waiting()) return;
    if (!code.value.trim()) {
      this.error.set('Enter the recovery code.');
      code.focus();
      return;
    }
    if (first.value.length < MIN_LENGTH || first.value.length > MAX_LENGTH) {
      this.error.set(`Use ${MIN_LENGTH} to ${MAX_LENGTH} characters.`);
      first.focus();
      return;
    }
    if (first.value !== second.value) {
      this.error.set('The two entries differ.');
      second.focus();
      return;
    }
    this.busy.set(true);
    this.error.set('');
    this.auth.useRecoveryCode(code.value, first.value).subscribe({
      next: () => {
        code.value = first.value = second.value = '';
        this.busy.set(false);
        this.recovering.set(false);
        this.recovered.set(true);
      },
      // The fields keep what was typed: a slip in a 25-character code should be fixable, not retyped.
      error: (e: unknown) => this.failed(e, 'Could not use the recovery code. Try again.'),
    });
  }

  private failed(e: unknown, fallback: string) {
    const f = authFailure(e, fallback);
    this.busy.set(false);
    this.error.set(f.message);
    if (f.wait > 0) {
      this.waiting.set(true);
      clearTimeout(this.timer);
      this.timer = setTimeout(() => this.waiting.set(false), f.wait * 1000);
    }
  }
}
