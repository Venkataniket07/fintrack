import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  OnInit,
  effect,
  inject,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Router } from '@angular/router';
import { map } from 'rxjs';
import { Dialog } from '@angular/cdk/dialog';
import { HistoryService } from '../../history.service';
import { importFailure } from '../../api-error';
import { AccountCoverage, CoverageGap, HistoryItem, UndoPreview, UndoResult } from '../../models/history';
import { Badge } from '../../shared/badge';
import { IsoDatePipe, formatIsoDate, localDay } from '../../shared/date';
import { EmptyState } from '../../shared/empty-state';
import { Money } from '../../shared/money';
import { HistoryAction, HistoryDetail, HistoryDetailData } from './history-detail';
import { ImportLauncher } from '../../shared/open-import';
import { LoadFailure } from '../../shared/load-failure';

interface Ask {
  kind: 'delete' | 'undo';
  item: HistoryItem;
  unlink: boolean; // undo: confirmed transfers use these rows, so the user is asked about unlinking
  edits: UndoPreview | null; // undo: what it would drop of the user's own choices; null until it is known
  understood: boolean; // undo: the user ticked that they accept losing those
}

const CHECK = { pass: 'Passed', fail: 'Failed', not_run: 'Not run' } as const;

// Every import, newest first, and what the statements cover per account. Deleting the stored file and
// undoing an import are confirmed in a panel first; neither runs on the first click.
@Component({
  selector: 'app-import-history',
  imports: [LoadFailure, Badge, EmptyState, IsoDatePipe, Money],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './history.scss',
  templateUrl: './history.html',
})
export class ImportHistory implements OnInit {
  protected readonly svc = inject(HistoryService);
  protected readonly importer = inject(ImportLauncher);
  private readonly dialogs = inject(Dialog);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);

  protected readonly dialog = signal<Ask | null>(null);
  protected readonly busy = signal(false);
  protected readonly problem = signal('');
  protected readonly notice = signal(''); // announced after an action
  private readonly cancelButton = viewChild<ElementRef<HTMLButtonElement>>('cancel');
  private opener: HTMLElement | null = null;
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  // The import the address asks to undo, as "Undo import" after an import does.
  private readonly asked = toSignal(this.route.queryParamMap.pipe(map((q) => Number(q.get('undo')))), {
    initialValue: 0,
  });

  constructor() {
    // A panel that opens takes the focus, on the safe choice.
    effect(() => this.cancelButton()?.nativeElement.focus());
    // Once the list is in, ask the usual question; nothing is undone without the answer.
    effect(() => {
      const id = this.asked();
      if (!id || this.svc.state() !== 'ready') return;
      untracked(() => this.undoAsked(id));
    });
  }

  ngOnInit() {
    this.svc.load();
  }

  private undoAsked(id: number) {
    const item = this.svc.items().find((i) => i.id === id && i.status === 'active');
    if (item) {
      this.open('undo', item);
      return;
    }
    this.notice.set('That import was already undone, or is no longer listed.');
    this.forgetAsked();
  }

  // The request stays in the address while its question is open: an import's later steps rebuild the page, which
  // then asks again instead of dropping it.
  private forgetAsked() {
    if (this.asked()) void this.router.navigate([], { relativeTo: this.route, queryParams: {}, replaceUrl: true });
  }

  protected check(i: HistoryItem): string {
    return CHECK[i.balance_check];
  }

  protected day(iso: string): string {
    return localDay(iso);
  }

  protected plural(n: number, one: string, many: string): string {
    return n === 1 ? one : many;
  }

  // One line for a folded account: how many statements, what they cover, and whether anything needs a look.
  protected coverageLine(c: AccountCoverage): string {
    const parts = [`${c.imports} ${this.plural(c.imports, 'statement', 'statements')}`];
    if (c.ranges.length > 0) {
      const from = c.ranges.map((r) => r.period_from).reduce((a, b) => (a < b ? a : b));
      const to = c.ranges.map((r) => r.period_to).reduce((a, b) => (a > b ? a : b));
      parts.push(`covers ${formatIsoDate(from)} to ${formatIsoDate(to)}`);
    }
    const look = c.gaps.length + c.jumps.length;
    parts.push(look === 0 ? 'no gaps' : `${look} to look at`);
    return parts.join(' · ');
  }

  protected gapNote(g: CoverageGap): string {
    if (g.balances_match === false) {
      return 'The balances differ across it, so something is missing.';
    }
    return 'A balance is unknown on one side, so it cannot be checked.';
  }

  // One import's details and its actions in a dialog. Undo and Delete file are asked about here on the page,
  // as before: the dialog only says which the user chose.
  protected details(item: HistoryItem) {
    const opener = this.host.nativeElement.querySelector<HTMLElement>(`[data-open="${item.id}"]`);
    const data: HistoryDetailData = { item, fileUrl: this.svc.fileUrl(item.id), check: this.check(item) };
    const ref = this.dialogs.open<HistoryAction | undefined>(HistoryDetail, {
      data,
      panelClass: 'ft-dialog',
      backdropClass: 'ft-dialog-backdrop',
      ariaLabelledBy: 'history-detail-title',
      restoreFocus: opener ?? true,
    });
    ref.closed.subscribe((action) => {
      if (action) this.open(action === 'undo' ? 'undo' : 'delete', item, opener);
    });
  }

  protected open(kind: Ask['kind'], item: HistoryItem, from: HTMLElement | null = null) {
    this.opener = from ?? (document.activeElement instanceof HTMLElement ? document.activeElement : null);
    this.dialog.set({ kind, item, unlink: false, edits: null, understood: false });
    this.problem.set('');
    this.notice.set('');
    if (kind === 'undo') this.loadEdits(item);
  }

  private loadEdits(item: HistoryItem) {
    this.svc.undoPreview(item.id).subscribe({
      next: (edits) => this.dialog.update((d) => (d?.item.id === item.id ? { ...d, edits, understood: false } : d)),
      error: (e: HttpErrorResponse) => this.problem.set(importFailure(e).message),
    });
  }

  // Undo waits for the counts, and for the tick when any of the user's own choices would be lost.
  protected canUndo(d: Ask): boolean {
    return d.edits !== null && (!this.loses(d.edits) || d.understood);
  }

  protected loses(e: UndoPreview): boolean {
    return e.rows_edited > 0 || e.rejected_pairs > 0;
  }

  protected setUnderstood(on: boolean) {
    this.dialog.update((d) => (d ? { ...d, understood: on } : d));
  }

  protected close() {
    this.dialog.set(null);
    this.forgetAsked();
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
    this.svc.undo(d.item.id, d.unlink, d.understood).subscribe({
      next: (r) => this.done(undoNotice(d.item.file_name, r)),
      error: (e: HttpErrorResponse) => {
        const failure = importFailure(e);
        if (failure.code === 'confirmed_links') {
          // Not undone. Ask whether to unlink the confirmed transfers too.
          this.busy.set(false);
          this.dialog.set({ ...d, unlink: true });
          this.problem.set(failure.message);
        } else if (failure.code === 'hand_edits') {
          // Choices were made after the counts were read: show the new counts and ask for the tick.
          this.busy.set(false);
          this.dialog.update((x) => (x ? { ...x, edits: null, understood: false } : x));
          this.loadEdits(d.item);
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
