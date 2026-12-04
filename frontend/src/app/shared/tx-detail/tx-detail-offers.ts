import { HttpErrorResponse } from '@angular/common/http';
import { DestroyRef, Injectable, inject, signal } from '@angular/core';
import { importFailure } from '../../api-error';
import { SimilarRows, Transaction } from '../../models/transaction';
import { Snackbar } from '../snackbar';
import { TxDetailSession, UndoApply } from './tx-detail-session';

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
  private readonly snackbar = inject(Snackbar);
  private said = '';
  private gone = false;

  constructor() {
    inject(DestroyRef).onDestroy(() => {
      this.gone = true;
      const u = this.session.undoApply();
      // Only while the line that offered it is still showing; typing a note has already taken it away.
      if (u && this.session.notice() === this.said) this.carry(u);
    });
  }

  lookUp(pick: Pick) {
    const { svc, row, notice } = this.session;
    svc.similar(row().id, pick.kind).subscribe({
      next: (found) => {
        const similar = this.worthChanging(pick, found);
        if (similar.count === 0) return;
        this.problem.set('');
        this.current.set({ ...pick, similar });
      },
      error: () => notice.update((n) => n + ' Could not look for similar rows.'),
    });
  }

  // A row the user set by hand to what they just chose has nothing to change, so it is not offered.
  private worthChanging(pick: Pick, found: SimilarRows): SimilarRows {
    const items = found.items.filter((t) => !this.byHand(pick.kind, t) || this.held(pick, t) !== (pick.kind === 'category' ? pick.key : pick.id));
    return { ...found, count: items.length, items };
  }

  private held(pick: Pick, t: Transaction) {
    return pick.kind === 'category' ? t.category_key : t.person_id;
  }

  private byHand(kind: 'category' | 'person', t: Transaction): boolean {
    return (kind === 'category' ? t.category_source : t.person_source) === 'manual';
  }

  heading(o: Offer): string {
    const hand = o.similar.items.filter((t) => this.byHand(o.kind, t)).length;
    const free = o.similar.count - hand;
    if (free > 0) return `Also apply ${o.label} to ${free} similar ${this.session.plural(free)}?`;
    return hand === 1
      ? `1 similar row was set by you. Change it to ${o.label}?`
      : `${hand} similar rows were set by you. Change them to ${o.label}?`;
  }

  dismiss() {
    this.current.set(null);
    this.problem.set('');
  }

  // Sends the ticked rows, in the order listed, and no others. `handSetIds` are the ticked rows the user had set
  // by hand; they are named apart so that only a deliberate tick ever changes one.
  apply(pick: { ids: number[]; handSetIds: number[] }) {
    const o = this.current();
    const { svc, row, data, notice, unsaved } = this.session;
    if (!o || this.applying()) return;
    this.applying.set(true);
    this.problem.set('');
    unsaved.set(null);
    const sent =
      o.kind === 'category'
        ? svc.applySimilar(row().id, o.key, pick.ids, pick.handSetIds)
        : svc.applySimilarPerson(row().id, o.id, pick.ids, pick.handSetIds);
    sent.subscribe({
      next: (r) => {
        this.applying.set(false);
        this.current.set(null);
        this.session.clearMessages();
        this.said = `Set ${o.label} on ${r.changed} more ${this.session.plural(r.changed)}.`;
        notice.set(this.said);
        if (r.previous.length > 0) {
          const applied = o.kind === 'category' ? { category_key: o.key } : { person_id: o.id };
          const undo = { applied, rows: r.previous };
          // Answered after the details were replaced by another row's: nothing on screen left to offer it.
          if (this.gone) this.carry(undo);
          else this.session.undoApply.set(undo);
        }
        this.session.otherRowsChanged.update((n) => n + 1);
        data.reload();
        data.changed();
      },
      error: (e: HttpErrorResponse) => {
        this.applying.set(false);
        if (this.gone) {
          // No panel is left to show it, and the user may think the rows were changed.
          this.snackbar.show(`Not applied. ${importFailure(e).message}`);
          return;
        }
        this.session.failed('similar', e, this.problem, () => this.apply(pick));
        if (importFailure(e).code === 'rows_changed') this.refresh(o);
      },
    });
  }

  // Takes the last apply back. A row the user changed since stays as it is, and the line says how many did.
  undo() {
    const u = this.session.undoApply();
    if (!u) return;
    // Gone while it is on its way, so a second click or a carried copy cannot send it again; back on a failure.
    this.session.undoApply.set(null);
    this.putBack(u, (text) => this.session.notice.set(text), () => this.session.undoApply.set(u));
  }

  private putBack(u: UndoApply, say: (text: string) => void, failed: () => void) {
    const { svc, data } = this.session;
    svc.undoSimilar(u.applied, u.rows).subscribe({
      next: ({ restored }) => {
        const left = u.rows.length - restored;
        say(
          `Put ${restored} ${this.session.plural(restored)} back` +
            (left > 0 ? `; ${left} changed since and stayed as they are.` : '.'),
        );
        this.session.otherRowsChanged.update((n) => n + 1);
        data.reload();
        data.changed();
      },
      error: (e: HttpErrorResponse) => {
        failed();
        say(`Not undone. ${importFailure(e).message}`);
      },
    });
  }

  // Following a related payment replaces these details, and with them the Undo beside the line. The snackbar
  // takes it over with the same rows and what they held, so the server still puts back only rows that hold the
  // applied value by hand; anything the user changed since stays.
  private carry(u: UndoApply) {
    this.snackbar.show(this.said, {
      run: () => this.putBack(u, (text) => this.snackbar.show(text), () => undefined),
    });
  }

  // The rows changed since the list was shown: nothing was sent, so show the list as it is now.
  private refresh(o: Offer) {
    const { svc, row, notice } = this.session;
    svc.similar(row().id, o.kind).subscribe({
      next: (found) => {
        const similar = this.worthChanging(o, found);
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
