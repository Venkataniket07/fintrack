import { HttpErrorResponse } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { importFailure } from '../../imports.service';
import { SimilarRows } from '../../models/transaction';
import { TxDetailSession } from './tx-detail-session';

// The category or person the user just chose, and the rows that look like the row they chose it for.
export type Offer =
  | { kind: 'category'; key: string; label: string; similar: SimilarRows }
  | { kind: 'person'; id: number; label: string; similar: SimilarRows };

type Pick =
  { kind: 'category'; key: string; label: string } | { kind: 'person'; id: number; label: string };

// The offer to apply a choice to the rows that look like this one; only the ticked rows are changed.
@Injectable()
export class TxDetailOffers {
  private readonly session = inject(TxDetailSession);

  readonly current = signal<Offer | null>(null);
  readonly problem = signal('');
  readonly applying = signal(false);

  lookUp(pick: Pick) {
    const { svc, row, notice } = this.session;
    svc.similar(row().id, pick.kind).subscribe({
      next: (similar) => {
        if (similar.count === 0) return;
        this.problem.set('');
        this.current.set({ ...pick, similar });
      },
      error: () => notice.update((n) => n + ' Could not look for similar rows.'),
    });
  }

  heading(o: Offer): string {
    return `Also apply ${o.label} to ${o.similar.count} similar ${this.session.plural(o.similar.count)}?`;
  }

  dismiss() {
    this.current.set(null);
    this.problem.set('');
  }

  // Sends the ticked rows, in the order listed, and no others.
  apply(ids: number[]) {
    const o = this.current();
    const { svc, row, data, notice, unsaved } = this.session;
    if (!o || this.applying()) return;
    this.applying.set(true);
    this.problem.set('');
    unsaved.set(null);
    const sent =
      o.kind === 'category'
        ? svc.applySimilar(row().id, o.key, ids)
        : svc.applySimilarPerson(row().id, o.id, ids);
    sent.subscribe({
      next: (r) => {
        this.applying.set(false);
        this.current.set(null);
        this.session.clearMessages();
        notice.set(`Set ${o.label} on ${r.changed} more ${this.session.plural(r.changed)}.`);
        data.reload();
        data.changed();
      },
      error: (e: HttpErrorResponse) => {
        this.applying.set(false);
        this.session.failed('similar', e, this.problem, () => this.apply(ids));
        if (importFailure(e).code === 'rows_changed') this.refresh(o);
      },
    });
  }

  // The rows changed since the list was shown: nothing was sent, so show the list as it is now.
  private refresh(o: Offer) {
    const { svc, row, notice } = this.session;
    svc.similar(row().id, o.kind).subscribe({
      next: (similar) => {
        if (similar.count === 0) {
          this.current.set(null);
          notice.set('No similar rows are left to change.');
          return;
        }
        this.current.set({ ...o, similar });
      },
      error: () => undefined,
    });
  }
}
