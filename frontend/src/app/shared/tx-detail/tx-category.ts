import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  computed,
  effect,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { CategoriesService } from '../../categories.service';
import { Badge } from '../badge';
import { formatIsoDate } from '../date';
import { Icon } from '../icon';
import { SimilarPanel } from '../similar-panel/similar-panel';
import { TxDetailOffers } from './tx-detail-offers';
import { TxDetailSession } from './tx-detail-session';

// The row's category. Picking one from the list is the decision, so it is saved at once and the rows that look
// like this one are offered the same.
@Component({
  selector: 'app-tx-category',
  imports: [Badge, Icon, SimilarPanel],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './tx-category.scss',
  templateUrl: './tx-category.html',
})
export class TxCategory {
  private readonly session = inject(TxDetailSession);
  protected readonly offers = inject(TxDetailOffers);
  protected readonly cats = inject(CategoriesService);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);

  protected readonly row = this.session.row;
  protected readonly date = this.session.date;
  protected readonly unsaved = this.session.unsaved;
  protected readonly saved = this.session.saved;
  // Two categories can share a label, one for each side of the money (Rent paid, Rent received): the list offers
  // the one that fits the row, so the two never look alike.
  protected readonly choices = computed(() => {
    const side = this.row().direction === 'debit' ? 'expense' : 'income';
    const all = this.cats.categories();
    return all.filter(
      (c) => !all.some((o) => o !== c && o.label === c.label && o.kind === side && c.kind !== side),
    );
  });

  protected readonly editing = signal(false);
  protected readonly saving = signal(false);
  protected readonly problem = signal('');

  private readonly editor = viewChild<ElementRef<HTMLSelectElement>>('categoryEditor');

  constructor() {
    // A list that opens takes the focus.
    effect(() => this.editor()?.nativeElement.focus());
  }

  protected retry() {
    this.session.retry();
  }

  protected toggle() {
    this.problem.set('');
    this.editing.update((v) => !v);
  }

  protected cancel(e: Event) {
    e.stopPropagation(); // Escape closes the list, not the dialog
    this.editing.set(false);
    this.problem.set('');
    this.session.refocus(this.host.nativeElement, 'change-category');
  }

  protected choose(e: Event) {
    const key = (e.target as HTMLSelectElement).value;
    if (key) this.save(key);
  }

  private save(key: string) {
    if (this.saving()) return;
    const { svc, row, unsaved, saved } = this.session;
    this.saving.set(true);
    this.problem.set('');
    unsaved.set(null);
    saved.set(null);
    svc.setCategory(row().id, key).subscribe({
      next: (done) => {
        this.saving.set(false);
        this.session.put(done);
        this.session.saved.set('category');
        this.editing.set(false);
        this.offers.current.set(null);
        this.session.clearMessages();
        this.session.notice.set(
          `Set ${this.cats.label(key)} on the row of ${formatIsoDate(done.txn_date)}.`,
        );
        this.session.refocus(this.host.nativeElement, 'change-category');
        this.offers.lookUp({ kind: 'category', key, label: this.cats.label(key) });
      },
      error: (err: HttpErrorResponse) => {
        this.saving.set(false);
        this.session.failed('category', err, this.problem, () => this.save(key));
      },
    });
  }
}
