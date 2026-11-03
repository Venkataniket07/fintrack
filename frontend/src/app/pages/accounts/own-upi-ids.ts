import { HttpErrorResponse } from '@angular/common/http';
import { ChangeDetectionStrategy, Component, OnInit, inject, signal } from '@angular/core';
import { OwnUpiId } from '../../models/transfer';
import { PartiesService, partyReason } from '../../parties.service';
import { IsoDatePipe } from '../../shared/date';
import { Snackbar } from '../../shared/snackbar';
import { TransfersService } from '../../transfers.service';

interface Problem {
  id: number;
  message: string;
}

// The UPI IDs named on the transfers you confirmed, asked about one at a time. A yes makes the ID yours, so the
// transfer finder counts it as a sign that a pair is your own money; a no is kept and the ID is not asked about again.
// Nothing is answered for you.
@Component({
  selector: 'app-own-upi-ids',
  imports: [IsoDatePipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './own-upi-ids.scss',
  templateUrl: './own-upi-ids.html',
})
export class OwnUpiIds implements OnInit {
  protected readonly transfers = inject(TransfersService);
  private readonly parties = inject(PartiesService);
  private readonly bar = inject(Snackbar);

  // The ID being answered; every button waits for it, so two answers are never in flight together.
  protected readonly busyId = signal<number | null>(null);
  protected readonly problem = signal<Problem | null>(null);

  ngOnInit() {
    this.transfers.loadOwnUpiIds();
  }

  protected reload() {
    this.transfers.loadOwnUpiIds();
  }

  protected answer(o: OwnUpiId, answer: 'yes' | 'no') {
    if (this.busyId() !== null) return;
    this.busyId.set(o.alias_id);
    this.problem.set(null);
    this.transfers.answerOwnUpiId(o.alias_id, answer).subscribe({
      next: (done) => {
        this.busyId.set(null);
        if (answer === 'no' || done.save_id === null) {
          this.bar.show(`${o.vpa} will not be asked about again.`);
          return;
        }
        const saveId = done.save_id;
        this.bar.show(`${o.vpa} is now one of your own UPI IDs.`, {
          run: () => this.undo(o, saveId),
        });
      },
      error: (e: HttpErrorResponse) => {
        this.busyId.set(null);
        this.problem.set({ id: o.alias_id, message: partyReason(e) });
      },
    });
  }

  // After an undo the ID is asked about again.
  private undo(o: OwnUpiId, saveId: number) {
    this.parties.undoLink(saveId).subscribe({
      next: () => {
        this.transfers.loadOwnUpiIds(true);
        this.bar.show(`Undone. ${o.vpa} is not marked as yours.`);
      },
      error: (e: HttpErrorResponse) => this.bar.show(partyReason(e)),
    });
  }

  protected seen(o: OwnUpiId): string {
    return `${o.transfers} ${o.transfers === 1 ? 'transfer' : 'transfers'}`;
  }
}
