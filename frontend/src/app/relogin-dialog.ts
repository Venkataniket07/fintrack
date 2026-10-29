import { DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  Signal,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { Router } from '@angular/router';
import { AuthService, authFailure } from './auth.service';

// What the service tells the box.
export interface ReloginData {
  writesRefused: Signal<number>;
}

@Component({
  selector: 'app-relogin-dialog',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './relogin-dialog.scss',
  templateUrl: './relogin-dialog.html',
})
export class ReloginDialog {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly ref = inject<DialogRef<boolean>>(DialogRef);
  protected readonly data = inject<ReloginData>(DIALOG_DATA);
  private readonly pw = viewChild.required<ElementRef<HTMLInputElement>>('pw');
  private timer: ReturnType<typeof setTimeout> | undefined;

  protected readonly error = signal('');
  protected readonly busy = signal(false);
  // True while the server asks for a wait after too many wrong passwords.
  protected readonly waiting = signal(false);

  constructor() {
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
        this.ref.close(true);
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

  protected toLoginPage() {
    const here = this.router.url;
    this.auth.expire();
    void this.router.navigate(['/login'], { queryParams: { next: here } });
    this.ref.close(false);
  }
}
