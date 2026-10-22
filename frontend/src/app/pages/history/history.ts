import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  OnInit,
  effect,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { RouterLink } from '@angular/router';
import { HistoryService } from '../../history.service';
import { importFailure } from '../../imports.service';
import { CoverageGap, HistoryItem, UndoResult } from '../../models/history';
import { Badge } from '../../shared/badge';
import { IsoDatePipe } from '../../shared/date';
import { EmptyState } from '../../shared/empty-state';
import { Money } from '../../shared/money';

interface Dialog {
  kind: 'delete' | 'undo';
  item: HistoryItem;
  unlink: boolean; // undo: confirmed transfers use these rows, so the user is asked about unlinking
}

const CHECK = { pass: 'Passed', fail: 'Failed', not_run: 'Not run' } as const;

// Every import, newest first, and what the statements cover per account. Deleting the stored file and
// undoing an import are confirmed in a panel first; neither runs on the first click.
@Component({
  selector: 'app-import-history',
  imports: [Badge, EmptyState, IsoDatePipe, Money, RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './history.scss',
  templateUrl: './history.html',
})
export class ImportHistory implements OnInit {
  protected readonly svc = inject(HistoryService);

  protected readonly dialog = signal<Dialog | null>(null);
  protected readonly busy = signal(false);
  protected readonly problem = signal('');
  protected readonly notice = signal(''); // announced after an action
  private readonly cancelButton = viewChild<ElementRef<HTMLButtonElement>>('cancel');
  private opener: HTMLElement | null = null;

  constructor() {
    // A panel that opens takes the focus, on the safe choice.
    effect(() => this.cancelButton()?.nativeElement.focus());
  }

  ngOnInit() {
    this.svc.load();
  }

  protected check(i: HistoryItem): string {
    return CHECK[i.balance_check];
  }

  protected day(iso: string): string {
    return iso.slice(0, 10);
  }

  protected plural(n: number, one: string, many: string): string {
    return n === 1 ? one : many;
  }

  protected gapNote(g: CoverageGap): string {
    if (g.balances_match === false) {
      return 'The balances differ across it, so something is missing.';
    }
    return 'A balance is unknown on one side, so it cannot be checked.';
  }

  protected open(kind: Dialog['kind'], item: HistoryItem) {
    this.opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    this.dialog.set({ kind, item, unlink: false });
    this.problem.set('');
    this.notice.set('');
  }

  protected close() {
    this.dialog.set(null);
    const back = this.opener;
    this.opener = null;
    if (back?.isConnected) back.focus();
  }

  protected confirmDelete() {
    const d = this.dialog();
    if (!d || this.busy()) return;
    this.busy.set(true);
    this.problem.set('');
    this.svc.deleteFile(d.item.id).subscribe({
      next: () => this.done(`Deleted the stored file of ${d.item.file_name}. Its rows stay.`),
      error: (e: HttpErrorResponse) => this.refused(e),
    });
  }

  protected confirmUndo() {
    const d = this.dialog();
    if (!d || this.busy()) return;
    this.busy.set(true);
    this.problem.set('');
    this.svc.undo(d.item.id, d.unlink).subscribe({
      next: (r) => this.done(undoNotice(d.item.file_name, r)),
      error: (e: HttpErrorResponse) => {
        const failure = importFailure(e);
        if (failure.code === 'confirmed_links') {
          // Not undone. Ask whether to unlink the confirmed transfers too.
          this.busy.set(false);
          this.dialog.set({ ...d, unlink: true });
          this.problem.set(failure.message);
        } else {
          this.refused(e);
        }
      },
    });
  }

  private done(message: string) {
    this.busy.set(false);
    this.close();
    this.notice.set(message);
    this.svc.load(true);
  }

  private refused(e: HttpErrorResponse) {
    this.busy.set(false);
    this.problem.set(importFailure(e).message);
  }
}

function undoNotice(file: string, r: UndoResult): string {
  const rows = `${r.rows_removed} ${r.rows_removed === 1 ? 'row' : 'rows'} removed`;
  const kept = r.rows_kept ? `, ${r.rows_kept} kept because another import has them` : '';
  const links = r.confirmed_links_removed
    ? `, ${r.confirmed_links_removed} confirmed ${r.confirmed_links_removed === 1 ? 'transfer' : 'transfers'} unlinked`
    : '';
  return `Undone ${file}: ${rows}${kept}${links}.`;
}
