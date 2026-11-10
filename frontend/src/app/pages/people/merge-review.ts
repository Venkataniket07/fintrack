import { DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';
import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { MergePreview, OfferReason, Party } from '../../models/party';
import { Transaction } from '../../models/transaction';
import { PartiesService, partyReason } from '../../parties.service';
import { TransactionsService } from '../../transactions.service';
import { IsoDatePipe } from '../../shared/date';
import { DialogFrame } from '../../shared/dialog-frame';
import { formatInr } from '../../shared/inr';
import { Money } from '../../shared/money';
import { ScoreFill } from '../../shared/score-fill';
import { Snackbar } from '../../shared/snackbar';

export interface MergeReviewData {
  source: Party; // merged into the target if the user confirms
  target: Party;
  title: string;
  why: string; // what made the app offer it, or what the user chose
  score?: number; // the app's offer only: 0 to 100, with the points of each reason
  reasons?: OfferReason[];
  kindLabel: (kind: Party['kind']) => string;
  canKeepApart?: boolean; // the app made this offer, so "Keep apart" answers it; a pair the user chose has none
}

const SHOWN = 3;

interface Side {
  party: Party;
  rows: Transaction[];
  loaded: boolean;
  failed: boolean;
}

// Both sides of a merge before it happens: their newest rows and what it does to the recurring payments. Nothing
// changes until Confirm merge; the merge can be undone from the note that follows.
@Component({
  selector: 'app-merge-review',
  imports: [DialogFrame, IsoDatePipe, Money, ScoreFill],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './merge-review.scss',
  templateUrl: './merge-review.html',
})
export class MergeReview implements OnInit {
  private readonly svc = inject(PartiesService);
  private readonly txns = inject(TransactionsService);
  private readonly bar = inject(Snackbar);
  private readonly destroyRef = inject(DestroyRef);
  protected readonly ref = inject<DialogRef<boolean>>(DialogRef);
  protected readonly data = inject<MergeReviewData>(DIALOG_DATA);

  protected readonly sides = signal<Side[]>([
    { party: this.data.source, rows: [], loaded: false, failed: false },
    { party: this.data.target, rows: [], loaded: false, failed: false },
  ]);
  protected readonly preview = signal<MergePreview | null>(null);
  protected readonly previewFailed = signal(false);
  protected readonly accepted = signal(false);
  protected readonly busy = signal(false);
  protected readonly error = signal('');

  protected readonly canConfirm = computed(() => {
    const p = this.preview();
    return p !== null && !this.busy() && (p.shared.length === 0 || this.accepted());
  });

  ngOnInit() {
    this.loadPreview();
    this.sides().forEach((_, i) => this.loadRows(i));
  }

  protected loadPreview() {
    this.previewFailed.set(false);
    this.svc
      .preview(this.data.source.id, this.data.target.id)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (p) => this.preview.set(p),
        error: () => this.previewFailed.set(true),
      });
  }

  // A person's rows are those that name them as payee or were given to them, the rows their count adds up.
  private loadRows(i: number) {
    const party = this.sides()[i].party;
    const rows =
      party.kind === 'person'
        ? this.txns.partyRows(party.id, SHOWN, 0)
        : this.txns.payeeRows(party.id, SHOWN, 0);
    rows.pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (page) => this.setSide(i, { rows: page.items, loaded: true, failed: false }),
      error: () => this.setSide(i, { failed: true }),
    });
  }

  private setSide(i: number, change: Partial<Side>) {
    this.sides.update((list) => list.map((s, j) => (j === i ? { ...s, ...change } : s)));
  }

  // Nothing is counted as missing before the rows have come: it would say "and 4 more rows" over an empty list.
  protected more(s: Side): number {
    return s.loaded ? Math.max(0, s.party.count - s.rows.length) : 0;
  }

  // Debit and credit apart: a payee that also refunds would otherwise show a net that hides both.
  protected amounts(p: Party): string {
    if (p.credit_paise === 0) return formatInr(p.debit_paise);
    if (p.debit_paise === 0) return formatInr(p.credit_paise);
    return `debit ${formatInr(p.debit_paise)} · credit ${formatInr(p.credit_paise)}`;
  }

  protected cadence(c: string): string {
    return c.replace('_', ' ');
  }

  protected accept(e: Event) {
    this.accepted.set((e.target as HTMLInputElement).checked);
  }

  protected keepApart() {
    if (this.busy()) return;
    const { source, target } = this.data;
    this.busy.set(true);
    this.error.set('');
    this.svc.keepApart(source.id, target.id).subscribe({
      next: () => {
        this.ref.close(true);
        this.bar.show(
          `Kept apart. “${source.name}” and “${target.name}” will not be offered again.`,
          {
            run: () =>
              this.svc.undoKeepApart(source.id, target.id).subscribe({
                next: () =>
                  this.bar.show(
                    `Taken back. “${source.name}” and “${target.name}” may be offered again.`,
                  ),
                error: (e: HttpErrorResponse) => this.bar.show(partyReason(e)),
              }),
          },
        );
      },
      error: (e: HttpErrorResponse) => {
        this.busy.set(false);
        this.error.set(partyReason(e));
      },
    });
  }

  protected confirm() {
    const p = this.preview();
    if (!this.canConfirm() || !p) return;
    const { source, target } = this.data;
    this.busy.set(true);
    this.error.set('');
    this.svc.merge(source.id, target.id, p.shared.length > 0 && this.accepted()).subscribe({
      next: (done) => {
        this.ref.close(true);
        this.bar.show(`Merged ${source.name} into ${target.name}.`, {
          run: () =>
            this.svc.undoMerge(done.merge_id).subscribe({
              next: () => this.bar.show('Merge undone.'),
              error: (e: HttpErrorResponse) => this.bar.show(partyReason(e)),
            }),
        });
      },
      error: (e: HttpErrorResponse) => {
        this.busy.set(false);
        this.error.set(partyReason(e));
      },
    });
  }
}
