import { HttpErrorResponse } from '@angular/common/http';
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { TxDetailSession } from './tx-detail-session';

export const NOTE_MAX = 500;

// The user's own note on the row, saved with Save note. What was typed is kept when a save is refused.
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

  protected readonly draft = signal(this.session.data.row.note ?? '');
  protected readonly saving = signal(false);
  protected readonly problem = signal('');
  protected readonly changed = computed(() => this.draft().trim() !== (this.row().note ?? ''));

  protected retry() {
    this.session.retry();
  }

  protected type(e: Event) {
    this.draft.set((e.target as HTMLTextAreaElement).value);
  }

  protected save() {
    if (this.saving() || !this.changed()) return;
    this.send(this.draft().trim() || null);
  }

  protected clear() {
    if (this.saving()) return;
    this.send(null);
  }

  private send(note: string | null) {
    this.saving.set(true);
    this.problem.set('');
    this.session.unsaved.set(null);
    this.session.svc.setNote(this.row().id, note).subscribe({
      next: (saved) => {
        this.saving.set(false);
        this.session.put(saved);
        this.draft.set(saved.note ?? '');
        this.session.notice.set(saved.note ? 'Note saved.' : 'Note cleared.');
      },
      error: (err: HttpErrorResponse) => {
        this.saving.set(false);
        this.session.failed('note', err, this.problem, () => this.send(note));
      },
    });
  }
}
