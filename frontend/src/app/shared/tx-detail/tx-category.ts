import { HttpErrorResponse } from '@angular/common/http';
import { ChangeDetectionStrategy, Component, ElementRef, computed, inject, signal } from '@angular/core';
import { CategoriesService } from '../../categories.service';
import { Icon } from '../icon';
import { Dropdown } from '../dropdown';
import { SimilarPanel } from '../similar-panel/similar-panel';
import { TxDetailOffers } from './tx-detail-offers';
import { TxDetailSession } from './tx-detail-session';

// The row's category, always shown as the list it is chosen from. Picking one is the decision, so it is saved at
// once and the rows that look like this one are offered the same.
@Component({
  selector: 'app-tx-category',
  imports: [Dropdown, Icon, SimilarPanel],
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
  // Two categories can share a label, one for each side of the money (Rent paid, Rent received): the list offers
  // the one that fits the row, so the two never look alike.
  protected readonly choices = computed(() => {
    const side = this.row().direction === 'debit' ? 'expense' : 'income';
    const all = this.cats.categories();
    return all.filter(
      (c) => !all.some((o) => o !== c && o.label === c.label && o.kind === side && c.kind !== side),
    );
  });

  // What the list offers: the choices that fit the row, and the row's own category when that is not among them.
  protected readonly options = computed(() => {
    const own = this.row().category_key;
    const list: { key: string; label: string }[] = this.choices();
    return own && !list.some((c) => c.key === own) ? [...list, { key: own, label: this.cats.label(own) }] : list;
  });

  protected readonly saving = signal(false);
  protected readonly problem = signal('');
  // What was just picked, until the save answers; the list shows the row's own category again if it is refused.
  private readonly picked = signal<string | null>(null);
  protected readonly shown = computed(() => this.picked() ?? this.row().category_key ?? '');

  protected retry() {
    this.session.retry();
  }

  protected choose(e: Event) {
    const list = e.target as HTMLSelectElement;
    if (!list.value) return;
    this.list = list;
    this.picked.set(list.value);
    this.save(list.value);
  }

  // The list the user picked from, put back to the row's own category when the save is refused.
  private list: HTMLSelectElement | null = null;

  private putBack() {
    this.picked.set(null);
    if (this.list) this.list.value = this.row().category_key ?? '';
  }

  // The rules' category replaces the user's choice. Unlike a pick, nothing is offered to the rows that look like this one.
  protected automatic() {
    if (this.saving()) return;
    const { svc, row, unsaved } = this.session;
    this.saving.set(true);
    this.problem.set('');
    unsaved.set(null);
    this.session.notice.set('Saving…');
    svc.automaticCategory(row().id).subscribe({
      next: (done) => {
        this.saving.set(false);
        this.session.put(done);
        this.offers.current.set(null);
        this.session.clearMessages();
        this.session.notice.set(
          `Back to automatic · ${done.category_key ? `category ${this.cats.label(done.category_key)}` : 'no category'}`,
        );
        this.session.refocus(this.host.nativeElement, 'category-select');
      },
      error: (err: HttpErrorResponse) => {
        this.saving.set(false);
        this.session.failed('category', err, this.problem, () => this.automatic());
      },
    });
  }

  private save(key: string) {
    if (this.saving()) return;
    const { svc, row, unsaved } = this.session;
    this.saving.set(true);
    this.problem.set('');
    unsaved.set(null);
    this.session.notice.set('Saving…');
    svc.setCategory(row().id, key).subscribe({
      next: (done) => {
        this.saving.set(false);
        this.picked.set(null);
        this.session.put(done);
        this.offers.current.set(null);
        this.session.clearMessages();
        this.session.notice.set(`Saved · category ${this.cats.label(key)}`);
        this.session.refocus(this.host.nativeElement, 'category-select');
        this.offers.lookUp({ kind: 'category', key, label: this.cats.label(key) });
      },
      error: (err: HttpErrorResponse) => {
        this.saving.set(false);
        this.session.failed('category', err, this.problem, () => this.save(key));
        // A refusal for want of a session keeps the pick to send again; any other puts the list back.
        if (this.unsaved() !== 'category') this.putBack();
      },
    });
  }
}
