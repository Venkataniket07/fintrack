import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  afterNextRender,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { Router } from '@angular/router';
import { AuthService, authFailure } from '../../auth.service';

const MIN_LENGTH = 12;
const MAX_LENGTH = 256;

@Component({
  selector: 'app-setup',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './auth-form.scss',
  templateUrl: './setup.html',
})
export class Setup {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly code = viewChild.required<ElementRef<HTMLInputElement>>('code');
  private readonly pw = viewChild.required<ElementRef<HTMLInputElement>>('pw');
  private readonly again = viewChild.required<ElementRef<HTMLInputElement>>('again');

  protected readonly codeError = signal('');
  protected readonly pwError = signal('');
  protected readonly againError = signal('');
  protected readonly error = signal('');
  protected readonly busy = signal(false);

  constructor() {
    afterNextRender(() => this.code().nativeElement.focus());
  }

  protected submit(event: Event) {
    event.preventDefault();
    if (this.busy()) return;
    const code = this.code().nativeElement;
    const first = this.pw().nativeElement;
    const second = this.again().nativeElement;

    const codeErr = !code.value.trim()
      ? 'Enter the setup code from the window where FinTrack was started.'
      : '';
    const pwErr =
      first.value.length < MIN_LENGTH || first.value.length > MAX_LENGTH
        ? `Use ${MIN_LENGTH} to ${MAX_LENGTH} characters.`
        : '';
    const againErr = first.value !== second.value ? 'The two entries differ.' : '';

    this.codeError.set(codeErr);
    this.pwError.set(pwErr);
    this.againError.set(againErr);
    this.error.set('');

    const invalid = codeErr ? code : pwErr ? first : againErr ? second : null;
    if (invalid) {
      invalid.focus();
      return;
    }

    this.busy.set(true);
    this.auth.setup(first.value, code.value.trim()).subscribe({
      next: () => {
        code.value = '';
        first.value = '';
        second.value = '';
        void this.router.navigateByUrl('/');
      },
      error: (e: unknown) => {
        this.busy.set(false);
        this.error.set(authFailure(e, 'Could not set the password. Try again.').message);
      },
    });
  }
}
