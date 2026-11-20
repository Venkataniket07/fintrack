import { DialogRef } from '@angular/cdk/dialog';
import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { FormControl, ReactiveFormsModule } from '@angular/forms';
import { SettingsService } from '../../settings.service';
import { DialogFrame } from '../../shared/dialog-frame';

@Component({
  selector: 'app-stored-statements',
  imports: [DialogFrame, ReactiveFormsModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './erase-all.scss',
  template: `
    <app-dialog-frame title="Delete stored statements">
      <p class="warning">This permanently deletes every stored original statement file.</p>
      <p>
        Transactions, accounts and import history stay. You can still undo imports. Download a
        backup first if you want to keep the originals. Backups you saved yourself stay.
      </p>
      <form (submit)="submit($event)">
        <div class="field">
          <label for="delete-statements-word">Type delete to confirm</label>
          <input
            id="delete-statements-word"
            [formControl]="word"
            autocomplete="off"
            spellcheck="false"
          />
        </div>
        @if (error()) {
          <p class="error" role="alert">{{ error() }}</p>
        }
        <div class="actions">
          <button type="submit" class="danger" [disabled]="busy()">
            {{ busy() ? 'Deleting…' : 'Delete stored statements' }}
          </button>
          <button type="button" [disabled]="busy()" (click)="cancel()">Keep statements</button>
        </div>
      </form>
    </app-dialog-frame>
  `,
})
export class StoredStatements {
  private readonly svc = inject(SettingsService);
  private readonly ref = inject<DialogRef<boolean>>(DialogRef);
  protected readonly word = new FormControl('', { nonNullable: true });
  protected readonly error = signal('');
  protected readonly busy = signal(false);
  // Told to the opener on close, so a page that lists the stored files can read them again. A retry after a partial
  // failure counts what the first try removed too.
  private removed = 0;

  protected cancel() {
    this.ref.close(this.removed > 0);
  }

  protected submit(event: Event) {
    event.preventDefault();
    if (this.busy()) return;
    if (this.word.value.trim().toLowerCase() !== 'delete') {
      this.error.set('Type delete to confirm.');
      return;
    }
    this.busy.set(true);
    this.ref.disableClose = true;
    this.error.set('');
    this.svc.deleteStatements().subscribe({
      next: (result) => {
        this.busy.set(false);
        this.ref.disableClose = false;
        this.removed += result.files_removed;
        if (result.failed_files) {
          const n = result.failed_files;
          this.error.set(
            `${n} ${n === 1 ? 'file could' : 'files could'} not be deleted. Close any apps using the files and try again.`,
          );
        } else {
          this.ref.close(this.removed > 0);
        }
      },
      error: () => {
        this.busy.set(false);
        this.ref.disableClose = false;
        this.error.set(
          'Could not finish deleting statements. Some files may already have been deleted. Try again.',
        );
      },
    });
  }
}
