import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import { catchError, concatMap, from, map, of, toArray } from 'rxjs';
import { MarkedPayee } from '../../models/party';
import { OwnPayee } from '../../models/transfer';
import { PartiesService, partyReason } from '../../parties.service';
import { IsoDatePipe, localDay } from '../../shared/date';
import { Dropdown } from '../../shared/dropdown';
import { InfoButton } from '../../shared/info';
import { Snackbar } from '../../shared/snackbar';
import { TransfersService } from '../../transfers.service';
import { LoadFailure } from '../../shared/load-failure';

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
  imports: [LoadFailure, Dropdown, InfoButton, IsoDatePipe],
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
  // The payees ticked in the list, to be marked together.
  protected readonly picked = signal<number[]>([]);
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
          this.bar.show(`Kept. ${o.payee_name} will not be asked about again.`, {
            run: () => this.takeBackNo(o.payee_name, done.alias_ids),
          });
          return;
        }
        // A payee marked as yours leaves the list the picker draws from.
        this.parties.loadMine(true);
        this.parties.load(true);
        this.marked([o.payee_name], [done.save_id]);
      },
      error: (e: HttpErrorResponse) => {
        this.busyId.set(null);
        this.problem.set({ id: o.payee_id, message: partyReason(e) });
      },
    });
  }

  // One request per payee, in order, so a refusal for one does not stop the rest. The ones that were saved are marked and
  // leave the list; the ones that were refused stay ticked, with the reason of the first.
  protected pick() {
    const chosen = this.pickable().filter((p) => this.picked().includes(p.id));
    if (chosen.length === 0 || this.busyId() !== null) return;
    this.busyId.set(-1);
    this.problem.set(null);
    from(chosen)
      .pipe(
        concatMap((p) =>
          this.parties.markMine(p.id).pipe(
            map((done) => ({
              payee: p,
              saveId: done.save_id,
              error: null as HttpErrorResponse | null,
            })),
            catchError((error: HttpErrorResponse) => of({ payee: p, saveId: null, error })),
          ),
        ),
        toArray(),
      )
      .subscribe((results) => {
        this.busyId.set(null);
        const saved = results.filter((r) => r.saveId !== null);
        const failed = results.find((r) => r.error);
        this.picked.set(results.filter((r) => r.error).map((r) => r.payee.id));
        if (failed?.error) this.problem.set({ id: -1, message: partyReason(failed.error) });
        if (saved.length === 0) return;
        this.transfers.loadOwnPayees(true);
        this.marked(
          saved.map((r) => r.payee.name),
          saved.map((r) => r.saveId as number),
        );
      });
  }

  protected takeBack(m: MarkedPayee) {
    if (this.busyId() !== null) return;
    this.busyId.set(m.payee_id);
    this.problem.set(null);
    this.parties.undoLink(m.save_id).subscribe({
      next: () => {
        this.busyId.set(null);
        this.afterUndo([m.payee_name]);
      },
      error: (e: HttpErrorResponse) => {
        this.busyId.set(null);
        this.problem.set({ id: m.payee_id, message: partyReason(e) });
      },
    });
  }

  protected choose(e: Event) {
    this.picked.set(
      [...(e.target as HTMLSelectElement).selectedOptions].map((o) => Number(o.value)),
    );
  }

  protected seen(o: OwnPayee): string {
    return `${o.transfers} ${o.transfers === 1 ? 'transfer' : 'transfers'}`;
  }

  // `saved_at` is a UTC timestamp; the day is the viewer's.
  protected day(m: MarkedPayee): string {
    return localDay(m.saved_at);
  }

  private marked(names: string[], saveIds: number[]) {
    const who = names.length === 1 ? `${names[0]} is you` : `${names.length} payees are you`;
    this.bar.show(
      `${who}. The transfer finder counts ${names.length === 1 ? 'it' : 'them'} as your own money.`,
      {
        run: () => this.undoFromBar(names, saveIds),
      },
    );
  }

  // After an undo the payees are asked about again.
  private undoFromBar(names: string[], saveIds: number[]) {
    from(saveIds)
      .pipe(
        concatMap((id) => this.parties.undoLink(id)),
        toArray(),
      )
      .subscribe({
        next: () => this.afterUndo(names),
        error: (e: HttpErrorResponse) => this.bar.show(partyReason(e)),
      });
  }

  // A No is kept against the payee's UPI IDs; sending them back makes it offered again.
  private takeBackNo(name: string, aliasIds: number[]) {
    this.transfers.undoOwnPayeeNo(aliasIds).subscribe({
      next: () => {
        this.transfers.loadOwnPayees(true);
        this.bar.show(`Put back. ${name} can be asked about again.`);
      },
      error: (e: HttpErrorResponse) => this.bar.show(partyReason(e)),
    });
  }

  private afterUndo(names: string[]) {
    this.parties.loadMine(true);
    this.transfers.loadOwnPayees(true);
    this.bar.show(
      `Undone. ${names.length === 1 ? `${names[0]} is` : `${names.length} payees are`} no longer you.`,
    );
  }
}
