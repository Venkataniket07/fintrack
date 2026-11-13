import { Dialog, DialogRef } from '@angular/cdk/dialog';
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
import { Router } from '@angular/router';
import { AuthService, authFailure } from '../../auth.service';
import { SettingsService } from '../../settings.service';
import { DialogFrame } from '../../shared/dialog-frame';

// Opened from the Erase all data row of Settings. The password is asked again, and the word "erase" typed, so one stray
// click cannot do it. Afterwards the app is as on a first run.
@Component({
  selector: 'app-erase-all',
  imports: [DialogFrame],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './erase-all.scss',
  templateUrl: './erase-all.html',
})
export class EraseAll {
  private readonly svc = inject(SettingsService);
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly dialogs = inject(Dialog);
  private readonly ref = inject<DialogRef<void>>(DialogRef);
  private readonly password = viewChild.required<ElementRef<HTMLInputElement>>('password');
  private readonly word = viewChild.required<ElementRef<HTMLInputElement>>('word');
  private timer: ReturnType<typeof setTimeout> | undefined;

  protected readonly error = signal('');
  protected readonly busy = signal(false);
  protected readonly waiting = signal(false);

  constructor() {
    inject(DestroyRef).onDestroy(() => clearTimeout(this.timer));
  }

  protected cancel() {
    this.ref.close();
  }

  protected submit(event: Event) {
    event.preventDefault();
    if (this.busy() || this.waiting()) return;
    const password = this.password().nativeElement;
    const word = this.word().nativeElement;
    if (!password.value) {
      this.error.set('Enter your password.');
      password.focus();
      return;
    }
    if (word.value.trim().toLowerCase() !== 'erase') {
      this.error.set('Type the word erase to confirm.');
      word.focus();
      return;
    }
    this.busy.set(true);
    this.error.set('');
    this.svc.eraseAll(password.value).subscribe({
      next: () => {
        password.value = word.value = '';
        this.auth.erased();
        this.dialogs.closeAll();
        void this.router.navigateByUrl('/setup');
      },
      error: (e: unknown) => {
        this.busy.set(false);
        const f = authFailure(e, 'Could not erase the data. Nothing was changed.');
        this.error.set(f.message);
        if (e instanceof HttpErrorResponse && e.status === 403) {
          password.value = '';
          password.focus();
        }
        if (f.wait > 0) {
          this.waiting.set(true);
          this.timer = setTimeout(() => this.waiting.set(false), f.wait * 1000);
        }
      },
    });
  }
}
