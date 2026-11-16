import { DialogRef } from '@angular/cdk/dialog';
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
import { AuthService, authFailure } from '../../auth.service';
import { DialogFrame } from '../../shared/dialog-frame';
import { Snackbar } from '../../shared/snackbar';

const MIN_LENGTH = 12;
const MAX_LENGTH = 256;

// Opened from the Password row of Settings. Other logins end; this one stays. A change closes it with a note.
@Component({
  selector: 'app-password-dialog',
  imports: [DialogFrame],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './password-dialog.scss',
  templateUrl: './password-dialog.html',
})
export class PasswordDialog {
  private readonly auth = inject(AuthService);
  private readonly ref = inject<DialogRef<void>>(DialogRef);
  private readonly bar = inject(Snackbar);
  private readonly current = viewChild.required<ElementRef<HTMLInputElement>>('current');
  private readonly first = viewChild.required<ElementRef<HTMLInputElement>>('first');
  private readonly second = viewChild.required<ElementRef<HTMLInputElement>>('second');
  private timer: ReturnType<typeof setTimeout> | undefined;

  protected readonly error = signal('');
  protected readonly busy = signal(false);
  // True while the server asks for a wait after too many wrong passwords.
  protected readonly waiting = signal(false);
  // The session ended under the change: the fields still hold what was typed, and Retry sends it once more.
  protected readonly unsaved = signal(false);

  constructor() {
    inject(DestroyRef).onDestroy(() => clearTimeout(this.timer));
  }

  protected cancel() {
    this.ref.close();
  }

  protected submit(event: Event) {
    event.preventDefault();
    this.send();
  }

  protected send() {
    if (this.busy() || this.waiting()) return;
    const current = this.current().nativeElement;
    const first = this.first().nativeElement;
    const second = this.second().nativeElement;
    this.unsaved.set(false);
    if (!current.value) {
      this.error.set('Enter your current password.');
      current.focus();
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
    this.auth.changePassword(current.value, first.value).subscribe({
      next: () => {
        current.value = first.value = second.value = '';
        this.busy.set(false);
        this.ref.close();
        this.bar.show('Password changed. Other logins have ended.');
      },
      error: (e: unknown) => {
        this.busy.set(false);
        if (e instanceof HttpErrorResponse && e.status === 401) {
          this.error.set('Not saved');
          this.unsaved.set(true);
          return;
        }
        const f = authFailure(e, 'Could not change the password. Try again.');
        this.error.set(f.message);
        if (e instanceof HttpErrorResponse && e.status === 403) {
          current.value = '';
          current.focus();
        }
        if (f.wait > 0) {
          this.waiting.set(true);
          this.timer = setTimeout(() => this.waiting.set(false), f.wait * 1000);
        }
      },
    });
  }
}
