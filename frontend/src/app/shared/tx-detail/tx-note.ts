import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  computed,
  inject,
  signal,
} from '@angular/core';
import { TxDetailSession } from './tx-detail-session';

export const NOTE_MAX = 500;
// How long typing stops before the note is saved.
export const NOTE_PAUSE_MS = 800;

// The user's own note on the row. It is saved by itself a moment after typing stops, or at once with Save note,
// or when the dialog closes. A refused save is not sent again by itself: what was typed stays, with a Retry.
@Component({
  selector: 'app-tx-note',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './tx-note.scss',
  templateUrl: './tx-note.html',
})
export class TxNote {
  private readonly session = inject(TxDetailSession);

  protected readonly noteMax = NOTE_MAX;
  protected readonly row = this.session.row;
  protected readonly date = this.session.date;
  protected readonly unsaved = this.session.unsaved;
  protected readonly saved = this.session.saved;

  protected readonly draft = signal(this.session.data.row.note ?? '');
  protected readonly saving = signal(false);
  protected readonly problem = signal('');
  protected readonly changed = computed(() => this.draft().trim() !== (this.row().note ?? ''));
  private pause: ReturnType<typeof setTimeout> | undefined;

  constructor() {
    // Closing the dialog within the pause must not lose what was typed.
    inject(DestroyRef).onDestroy(() => {
      if (this.pause !== undefined) this.save();
    });
  }

  protected retry() {
    this.session.retry();
  }

  protected type(e: Event) {
    this.draft.set((e.target as HTMLTextAreaElement).value);
    this.session.saved.set(null);
    this.stopWaiting();
    this.pause = setTimeout(() => this.save(), NOTE_PAUSE_MS);
  }

  private stopWaiting() {
    clearTimeout(this.pause);
    this.pause = undefined;
  }

  protected save() {
    this.stopWaiting();
    if (this.saving() || !this.changed()) return;
    this.send(this.draft().trim() || null);
  }

  protected clear() {
    this.stopWaiting();
    if (this.saving()) return;
    this.send(null);
  }

  private send(note: string | null) {
    this.saving.set(true);
    this.problem.set('');
    this.session.unsaved.set(null);
    this.session.saved.set(null);
    this.session.svc.setNote(this.row().id, note).subscribe({
      next: (done) => {
        this.saving.set(false);
        this.session.put(done);
        this.draft.set(done.note ?? '');
        this.session.saved.set('note');
        this.session.notice.set(done.note ? 'Note saved.' : 'Note cleared.');
      },
      error: (err: HttpErrorResponse) => {
        this.saving.set(false);
        this.session.failed('note', err, this.problem, () => this.send(note));
      },
    });
  }
}
