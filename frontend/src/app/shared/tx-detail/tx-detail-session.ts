import { DIALOG_DATA } from '@angular/cdk/dialog';
import { HttpErrorResponse } from '@angular/common/http';
import {
  Injectable,
  Injector,
  afterNextRender,
  computed,
  inject,
  linkedSignal,
  signal,
  type WritableSignal,
} from '@angular/core';
import { importFailure } from '../../api-error';
import { Earlier, Transaction } from '../../models/transaction';
import { TransactionsService } from '../../transactions.service';
import { formatIsoDate } from '../date';

// Where a save was refused for want of a session; that part shows Retry.
export type Part = 'category' | 'person' | 'note' | 'similar' | 'undo';

// What a bulk apply put on the rows and what they held before: all Undo needs to send.
export interface UndoApply {
  applied: { category_key: string } | { person_id: number };
  rows: Earlier[];
}

// What TxList hands the dialog: the row, and how to tell the list that something changed.
export interface TxDetailData {
  row: Transaction;
  changed: () => void; // a category, person, note or link changed: the totals elsewhere may move
  reload: () => void; // the list's rows are out of date; load the page again, quietly
  open?: (row: Transaction) => void; // show a related payment in place of this row
  back?: () => void; // present once a related payment was followed: show the row before it again
  // Set when these details replaced another row's, not when the list opened them; `from` is the row just left.
  moved?: { how: 'forward' } | { how: 'back'; from: number };
}

// What the parts of one open detail panel share: the row as the list holds it now, the line announced after a
// save, and the part whose save the ended session refused. One is provided by each panel.
@Injectable()
export class TxDetailSession {
  readonly data = inject<TxDetailData>(DIALOG_DATA);
  readonly svc = inject(TransactionsService);
  private readonly injector = inject(Injector);

  // The row as the list holds it now; kept as it was if a reload leaves it out of the filter.
  readonly row = linkedSignal<Transaction[], Transaction>({
    source: this.svc.items,
    computation: (items, prev) =>
      items.find((t) => t.id === this.data.row.id) ?? prev?.value ?? this.data.row,
  });
  readonly date = computed(() => formatIsoDate(this.row().txn_date));
  // The one line under the fields: "Saving…", then what was saved, until anything else is changed.
  readonly notice = signal('');
  readonly undoLink = signal<number | null>(null); // the link just made, which Undo removes
  readonly undoProblem = signal('');
  readonly undoApply = signal<UndoApply | null>(null); // the rows just changed by "apply to similar rows"
  // Counts the bulk applies and their undos; a list of the payee's other rows is out of date after each.
  readonly otherRowsChanged = signal(0);
  // The part whose save the ended session refused, and how to send it once more. Nothing sends it by itself.
  readonly unsaved = signal<Part | null>(null);
  private again: (() => void) | null = null;

  // The row's own copy of the answer replaces it in the list; the list's totals elsewhere may move.
  put(row: Transaction) {
    this.row.set(row);
    this.svc.replace(row);
    this.data.changed();
  }

  refocus(host: HTMLElement, control: string) {
    afterNextRender(() => host.querySelector<HTMLElement>(`[data-${control}]`)?.focus(), {
      injector: this.injector,
    });
  }

  // A refusal for want of a session keeps what was chosen or typed and offers Retry; any other has its own reason.
  failed(part: Part, err: HttpErrorResponse, problem: WritableSignal<string>, again: () => void) {
    const failure = importFailure(err);
    this.notice.set('');
    if (failure.code === 'not_signed_in') {
      problem.set('Not saved');
      this.unsaved.set(part);
      this.again = again;
    } else {
      problem.set(failure.message);
    }
  }

  retry() {
    const again = this.again;
    this.again = null;
    this.unsaved.set(null);
    again?.();
  }

  // Replacing these details loses a refused save still waiting for Retry, so that is dealt with first.
  leave(go: () => void) {
    if (this.unsaved() !== null) {
      this.notice.set('A change here is not saved yet. Retry it before leaving this transaction.');
      return;
    }
    go();
  }

  clearMessages() {
    this.notice.set('');
    this.undoLink.set(null);
    this.undoProblem.set('');
    this.undoApply.set(null);
  }

  plural(n: number): string {
    return n === 1 ? 'row' : 'rows';
  }
}
