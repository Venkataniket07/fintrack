import { HttpErrorResponse } from '@angular/common/http';
import { ChangeDetectionStrategy, Component, OnInit, computed, inject, signal } from '@angular/core';
import { MarkedPayee } from '../../models/party';
import { OwnPayee } from '../../models/transfer';
import { PartiesService, partyReason } from '../../parties.service';
import { IsoDatePipe } from '../../shared/date';
import { InfoButton } from '../../shared/info';
import { Snackbar } from '../../shared/snackbar';
import { TransfersService } from '../../transfers.service';

interface Problem {
  id: number;
  message: string;
}

// The payees on the transfers you confirmed, asked about one at a time, and the ones you said are you. A yes marks the
// payee as yours, as in People, so the transfer finder counts it as a sign that a pair is your own money; a no is kept
// and the payee is not asked about again. A payee that was not offered can be picked from the list. Nothing is answered
// for you.
@Component({
  selector: 'app-own-payees',
  imports: [InfoButton, IsoDatePipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './own-payees.scss',
  templateUrl: './own-payees.html',
})
export class OwnPayees implements OnInit {
  protected readonly transfers = inject(TransfersService);
  protected readonly parties = inject(PartiesService);
  private readonly bar = inject(Snackbar);

  // The payee being answered or taken back; every button waits for it, so two answers are never in flight together.
  protected readonly busyId = signal<number | null>(null);
  protected readonly problem = signal<Problem | null>(null);
  protected readonly picked = signal('');
  // Merchants and institutions only: a person is never the user's payee, and a payee already marked has left the list.
  protected readonly pickable = computed(() =>
    this.parties.parties().filter((p) => p.kind === 'merchant' || p.kind === 'institution'),
  );
  protected readonly toAnswer = computed(() => {
    const n = this.transfers.ownPayees().length;
    return n ? `${n} to answer` : 'None to answer';
  });
  protected readonly yours = computed(() => {
    const n = this.parties.mine().length;
    return `${n} ${n === 1 ? 'payee' : 'payees'}`;
  });

  ngOnInit() {
    this.transfers.loadOwnPayees();
    this.parties.loadMine();
    this.parties.load();
  }

  protected reload() {
    this.transfers.loadOwnPayees();
    this.parties.loadMine();
  }

  protected answer(o: OwnPayee, answer: 'yes' | 'no') {
    if (this.busyId() !== null) return;
    this.busyId.set(o.payee_id);
    this.problem.set(null);
    this.transfers.answerOwnPayee(o.payee_id, answer).subscribe({
      next: (done) => {
        this.busyId.set(null);
        if (answer === 'no' || done.save_id === null) {
          this.bar.show(`Kept. ${o.payee_name} will not be asked about again.`);
          return;
        }
        // A payee marked as yours leaves the list the picker draws from.
        this.parties.loadMine(true);
        this.parties.load();
        this.marked(o.payee_name, done.save_id);
      },
      error: (e: HttpErrorResponse) => {
        this.busyId.set(null);
        this.problem.set({ id: o.payee_id, message: partyReason(e) });
      },
    });
  }

  protected pick() {
    const id = Number(this.picked());
    const payee = this.pickable().find((p) => p.id === id);
    if (!payee || this.busyId() !== null) return;
    this.busyId.set(id);
    this.problem.set(null);
    this.parties.markMine(id).subscribe({
      next: (done) => {
        this.busyId.set(null);
        this.picked.set('');
        this.transfers.loadOwnPayees(true);
        this.marked(payee.name, done.save_id);
      },
      error: (e: HttpErrorResponse) => {
        this.busyId.set(null);
        this.problem.set({ id: -1, message: partyReason(e) });
      },
    });
  }

  protected takeBack(m: MarkedPayee) {
    if (this.busyId() !== null) return;
    this.busyId.set(m.payee_id);
    this.problem.set(null);
    this.parties.undoLink(m.save_id).subscribe({
      next: () => {
        this.busyId.set(null);
        this.afterUndo(m.payee_name);
      },
      error: (e: HttpErrorResponse) => {
        this.busyId.set(null);
        this.problem.set({ id: m.payee_id, message: partyReason(e) });
      },
    });
  }

  protected choose(e: Event) {
    this.picked.set((e.target as HTMLSelectElement).value);
  }

  protected seen(o: OwnPayee): string {
    return `${o.transfers} ${o.transfers === 1 ? 'transfer' : 'transfers'}`;
  }

  // `saved_at` is a timestamp; the day is its first ten characters.
  protected day(m: MarkedPayee): string {
    return m.saved_at.slice(0, 10);
  }

  private marked(name: string, saveId: number) {
    this.bar.show(`${name} is you. The transfer finder counts it as your own money.`, {
      run: () => this.undoFromBar(name, saveId),
    });
  }

  // After an undo the payee is asked about again.
  private undoFromBar(name: string, saveId: number) {
    this.parties.undoLink(saveId).subscribe({
      next: () => this.afterUndo(name),
      error: (e: HttpErrorResponse) => this.bar.show(partyReason(e)),
    });
  }

  private afterUndo(name: string) {
    this.parties.loadMine(true);
    this.transfers.loadOwnPayees(true);
    this.bar.show(`Undone. ${name} is no longer you.`);
  }
}
