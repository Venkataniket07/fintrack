import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  afterNextRender,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { AuthService, authFailure, safeNext } from '../../auth.service';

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
  private readonly pw = viewChild.required<ElementRef<HTMLInputElement>>('pw');
  private timer: ReturnType<typeof setTimeout> | undefined;

  protected readonly error = signal('');
  protected readonly busy = signal(false);
  // True while the server asks for a wait after too many wrong passwords.
  protected readonly waiting = signal(false);

  constructor() {
    afterNextRender(() => this.pw().nativeElement.focus());
    inject(DestroyRef).onDestroy(() => clearTimeout(this.timer));
  }

  protected submit(event: Event) {
    event.preventDefault();
    const input = this.pw().nativeElement;
    if (this.busy() || this.waiting()) return;
    if (!input.value) {
      this.error.set('Enter the password.');
      return;
    }
    this.busy.set(true);
    this.error.set('');
    this.auth.login(input.value).subscribe({
      next: () => {
        input.value = '';
        void this.router.navigateByUrl(safeNext(this.route.snapshot.queryParamMap.get('next')));
      },
      error: (e: unknown) => {
        const f = authFailure(e, 'Could not log in. Try again.');
        input.value = '';
        input.focus();
        this.busy.set(false);
        this.error.set(f.message);
        if (f.wait > 0) {
          this.waiting.set(true);
          this.timer = setTimeout(() => this.waiting.set(false), f.wait * 1000);
        }
      },
    });
  }
}
