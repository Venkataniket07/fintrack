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
import { NameSuggestion } from '../../models/person';
import { Party } from '../../models/party';
import { PartiesService, partyReason } from '../../parties.service';
import { IsoDatePipe } from '../../shared/date';
import { DialogFrame } from '../../shared/dialog-frame';
import { Money } from '../../shared/money';
import { Snackbar } from '../../shared/snackbar';
import { LoadFailure } from '../../shared/load-failure';

export interface NameMatchesData {
  person: Party;
}

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

// Rows nobody has been given whose cleaned name equals the person's name or a name on their rows. Nothing is ticked and
// nothing changes until the user links the rows ticked; one Undo takes the link back.
@Component({
  selector: 'app-name-matches',
  imports: [LoadFailure, DialogFrame, IsoDatePipe, Money],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './name-matches.scss',
  templateUrl: './name-matches.html',
})
export class NameMatches implements OnInit {
  private readonly svc = inject(PartiesService);
  private readonly bar = inject(Snackbar);
  private readonly destroyRef = inject(DestroyRef);
  protected readonly ref = inject<DialogRef<boolean>>(DialogRef);
  protected readonly person = inject<NameMatchesData>(DIALOG_DATA).person;

  protected readonly items = signal<NameSuggestion[]>([]);
  protected readonly total = signal(0);
  protected readonly state = signal<'loading' | 'error' | 'ready'>('loading');
  protected readonly loadingMore = signal(false);
  protected readonly ticked = signal<ReadonlySet<number>>(new Set());
  protected readonly busy = signal(false);
  protected readonly error = signal('');
  // How many rows the save left because they use a UPI ID of the rows linked; the user answers before it goes on.
  protected readonly ask = signal<number | null>(null);

  protected readonly count = computed(() => this.ticked().size);
  protected readonly allTicked = computed(
    () => this.items().length > 0 && this.items().every((i) => this.ticked().has(i.id)),
  );
  protected readonly label = computed(() =>
    this.count() === 0 ? 'Link ticked rows' : `Link ${plural(this.count(), 'row', 'rows')}`,
  );

  ngOnInit() {
    this.load();
  }

  protected load() {
    this.state.set('loading');
    this.svc
      .nameSuggestions(this.person.id)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (page) => {
          this.items.set(page.items);
          this.total.set(page.total);
          this.state.set('ready');
        },
        error: () => this.state.set('error'),
      });
  }

  protected more() {
    this.loadingMore.set(true);
    this.svc
      .nameSuggestions(this.person.id, this.items().length)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (page) => {
          this.items.update((list) => [
            ...list,
            ...page.items.filter((p) => !list.some((i) => i.id === p.id)),
          ]);
          this.total.set(page.total);
          this.loadingMore.set(false);
        },
        error: () => {
          this.loadingMore.set(false);
          this.error.set('Could not load more rows. Try again.');
        },
      });
  }

  protected isTicked(i: NameSuggestion): boolean {
    return this.ticked().has(i.id);
  }

  protected toggle(i: NameSuggestion) {
    this.ticked.update((s) => {
      const next = new Set(s);
      if (!next.delete(i.id)) next.add(i.id);
      return next;
    });
    this.ask.set(null);
  }

  protected toggleAll() {
    this.ticked.set(this.allTicked() ? new Set() : new Set(this.items().map((i) => i.id)));
    this.ask.set(null);
  }

  protected why(i: NameSuggestion): string {
    return i.matched === 'name'
      ? 'Same name as the person'
      : 'Same name as a row already given to them';
  }

  protected submit(e: Event) {
    e.preventDefault();
    this.save();
  }

  protected answer(linkFuture: boolean) {
    this.ask.set(null);
    this.save(linkFuture);
  }

  private save(linkFuture?: boolean) {
    if (this.busy() || this.count() === 0) return;
    this.busy.set(true);
    this.error.set('');
    const ids = this.items()
      .filter((i) => this.ticked().has(i.id))
      .map((i) => i.id);
    this.svc.saveLink(this.person.id, ids, linkFuture).subscribe({
      next: (done) => {
        this.ref.close(true);
        const left = done.skipped_hand_set
          ? ` ${plural(done.skipped_hand_set, 'row you set by hand was', 'rows you set by hand were')} left alone.`
          : '';
        if (done.save_id === null) {
          this.bar.show(`Nothing was linked.${left}`);
          return;
        }
        this.bar.show(
          `Linked ${plural(done.linked, 'row', 'rows')} to ${this.person.name}.${left}`,
          {
            run: () =>
              this.svc.undoLink(done.save_id as number).subscribe({
                next: () => this.bar.show('Link undone.'),
                error: (err: HttpErrorResponse) => this.bar.show(partyReason(err)),
              }),
          },
        );
      },
      error: (err: HttpErrorResponse) => {
        this.busy.set(false);
        const detail = (err.error as { detail?: { code?: string; count?: number } } | null)?.detail;
        if (err.status === 409 && detail?.code === 'unticked_rows') {
          this.ask.set(detail.count ?? 0);
          return;
        }
        this.error.set(partyReason(err));
      },
    });
  }
}
