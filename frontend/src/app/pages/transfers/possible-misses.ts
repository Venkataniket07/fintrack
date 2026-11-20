import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  Injector,
  OnInit,
  afterNextRender,
  computed,
  inject,
  output,
  signal,
} from '@angular/core';
import { importFailure } from '../../imports.service';
import { MissAnswer, MissedPair } from '../../models/transfer';
import { Snackbar } from '../../shared/snackbar';
import { EmptyState } from '../../shared/empty-state';
import { IsoDatePipe, formatIsoDate } from '../../shared/date';
import { Icon } from '../../shared/icon';
import { formatInr } from '../../shared/inr';
import { Money } from '../../shared/money';
import { ScoreFill } from '../../shared/score-fill';
import { TransfersService } from '../../transfers.service';
import { LoadFailure } from '../../shared/load-failure';

// A refusal that means the list on screen is out of date: nothing was changed, so show it as it is now.
const STALE = ['already_answered', 'not_a_near_miss', 'transaction_not_found', 'already_linked'];

// Pairs of rows with the same amount and the same day but no sign they are the user's own money. The user
// answers each once: Yes links them, No hides the pair (Undo in the small note brings it back), Skip asks again next time. The answers are
// also the key the matcher is measured against.
@Component({
  selector: 'app-possible-misses',
  imports: [LoadFailure, EmptyState, Icon, IsoDatePipe, Money, ScoreFill],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './possible-misses.scss',
  templateUrl: './possible-misses.html',
})
export class PossibleMisses implements OnInit {
  protected readonly svc = inject(TransfersService);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly injector = inject(Injector);
  private readonly bar = inject(Snackbar);

  // A Yes changes what the other tabs count, so the page refreshes them.
  readonly decided = output<void>();

  protected readonly busy = signal(false);
  protected readonly notice = signal('');
  protected readonly problem = signal<{ id: number; message: string } | null>(null);
  // Skipped pairs go to the end, for this visit only; they are asked again the next time.
  private readonly skipped = signal<ReadonlySet<number>>(new Set());
  protected readonly ordered = computed(() => {
    const items = this.svc.misses().items;
    const skipped = this.skipped();
    return [
      ...items.filter((p) => !skipped.has(this.key(p))),
      ...items.filter((p) => skipped.has(this.key(p))),
    ];
  });

  ngOnInit() {
    // Already loaded for the tab's count: refresh without taking the pairs off the screen.
    this.svc.loadMisses(this.svc.missesState() === 'ready');
  }

  protected reload() {
    this.svc.loadMisses();
  }

  protected key(p: MissedPair): number {
    return p.debit.transaction?.id ?? 0;
  }

  // "₹12,000.00 · Account B to Account A"
  protected title(p: MissedPair): string {
    return `${formatInr(p.debit.transaction?.amount_paise)} · ${p.debit.account_name} to ${p.credit.account_name}`;
  }

  // "08 Sep 2026 to 10 Sep 2026", or the one date when both rows are on the same day.
  protected dates(p: MissedPair): string {
    const out = formatIsoDate(p.debit.transaction?.txn_date);
    const into = formatIsoDate(p.credit.transaction?.txn_date);
    return out === into ? out : `${out} to ${into}`;
  }

  protected days(p: MissedPair): string {
    return p.days_apart === 0
      ? 'same day'
      : `${p.days_apart} ${p.days_apart === 1 ? 'day' : 'days'} apart`;
  }

  // Names the pair, so a screen reader hears which of many buttons it is on.
  protected label(lead: string, p: MissedPair): string {
    return `${lead} the transfer of ${formatInr(p.debit.transaction?.amount_paise)} from ${p.debit.account_name} to ${p.credit.account_name}`;
  }

  // The snackbar's Undo for a No: the pair is asked about again, so the list and the other tabs' counts are read again.
  private takeBack(debitId: number, creditId: number) {
    this.svc.undoMiss({ debit_transaction_id: debitId, credit_transaction_id: creditId }).subscribe({
      next: () => {
        this.bar.show('Put back. This pair can be asked about again.');
        this.svc.loadMisses(true);
        this.decided.emit();
      },
      error: (e: HttpErrorResponse) => this.bar.show(`Not undone. ${importFailure(e).message}`),
    });
  }

  protected answer(p: MissedPair, how: MissAnswer) {
    const debit = p.debit.transaction;
    const credit = p.credit.transaction;
    if (this.busy() || !debit || !credit) return;
    this.busy.set(true);
    this.notice.set('');
    this.problem.set(null);
    this.svc
      .answerMiss({ debit_transaction_id: debit.id, credit_transaction_id: credit.id, answer: how })
      .subscribe({
        next: () => {
          this.busy.set(false);
          if (how === 'yes') {
            this.notice.set(
              'Linked. It is now left out of spending and income totals; undo it from the Confirmed tab.',
            );
          } else {
            this.bar.show('Noted. This pair will not be asked again.', {
              run: () => this.takeBack(debit.id, credit.id),
            });
          }
          this.svc.loadMisses(true);
          this.decided.emit();
          this.refocus();
        },
        error: (e: HttpErrorResponse) => {
          this.busy.set(false);
          const failure = importFailure(e);
          if (STALE.includes(failure.code)) {
            // The pair is about to leave the list, so the message cannot stay beside it.
            this.notice.set(failure.message);
            this.svc.loadMisses(true);
          } else {
            this.problem.set({ id: this.key(p), message: failure.message });
          }
        },
      });
  }

  protected skip(p: MissedPair) {
    this.notice.set('Skipped. It will be asked again next time.');
    this.problem.set(null);
    this.skipped.update((s) => new Set(s).add(this.key(p)));
  }

  // The button that was pressed is gone with its pair, so the heading takes the focus.
  private refocus() {
    afterNextRender(
      () => this.host.nativeElement.querySelector<HTMLElement>('[data-list-heading]')?.focus(),
      {
        injector: this.injector,
      },
    );
  }
}
