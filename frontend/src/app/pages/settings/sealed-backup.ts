import { DialogRef } from '@angular/cdk/dialog';
import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { SettingsService } from '../../settings.service';
import { DialogFrame } from '../../shared/dialog-frame';
import { saveFile } from '../../shared/save-file';
import { Snackbar } from '../../shared/snackbar';

const MIN_LENGTH = 12;
const MAX_LENGTH = 256;

// Opened from the Sealed backup row of Settings. The server seals the zip with the passphrase; there is no way to open
// it without it, and the app does not keep it.
@Component({
  selector: 'app-sealed-backup',
  imports: [DialogFrame],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './password-dialog.scss',
  templateUrl: './sealed-backup.html',
})
export class SealedBackup {
  private readonly svc = inject(SettingsService);
  private readonly ref = inject<DialogRef<void>>(DialogRef);
  private readonly bar = inject(Snackbar);
  private readonly first = viewChild.required<ElementRef<HTMLInputElement>>('first');
  private readonly second = viewChild.required<ElementRef<HTMLInputElement>>('second');

  protected readonly error = signal('');
  protected readonly busy = signal(false);

  protected cancel() {
    this.ref.close();
  }

  protected submit(event: Event) {
    event.preventDefault();
    if (this.busy()) return;
    const first = this.first().nativeElement;
    const second = this.second().nativeElement;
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
    this.svc.sealedBackup(first.value).subscribe({
      next: ({ blob, name }) => {
        first.value = second.value = '';
        saveFile(blob, name);
        this.busy.set(false);
        this.ref.close();
        this.bar.show('Sealed backup saved. Keep the passphrase: it cannot be recovered.');
      },
      error: (e: unknown) => {
        this.busy.set(false);
        this.error.set(
          e instanceof HttpErrorResponse && e.status === 0
            ? 'Could not reach the local API. Check that it is running.'
            : 'Could not make the backup. Try again.',
        );
      },
    });
  }
}
