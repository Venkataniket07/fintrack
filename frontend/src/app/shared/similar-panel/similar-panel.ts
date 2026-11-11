import { NgTemplateOutlet } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  computed,
  effect,
  inject,
  input,
  linkedSignal,
  output,
  viewChild,
} from '@angular/core';
import { AccountsService } from '../../accounts.service';
import { CategoriesService } from '../../categories.service';
import { SimilarRows, Transaction } from '../../models/transaction';
import { IsoDatePipe } from '../date';
import { Money } from '../money';

// "Also apply this to N similar rows?": the rows that look like the one the user just changed, all ticked.
// Rows the user set by hand are listed apart, unticked, and change only if ticked.
// Nothing is sent until the user applies, and only the ticked rows are. Serves both a category and a person.
@Component({
  selector: 'app-similar-panel',
  imports: [IsoDatePipe, Money, NgTemplateOutlet],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './similar-panel.scss',
  templateUrl: './similar-panel.html',
})
export class SimilarPanel {
  readonly heading = input.required<string>();
  readonly similar = input.required<SimilarRows>();
  readonly kind = input.required<'category' | 'person'>();
  readonly problem = input(''); // why the last apply failed
  readonly busy = input(false);
  readonly retryable = input(false); // the last apply was refused for want of a session and can be sent once more
  readonly apply = output<{ ids: number[]; handSetIds: number[] }>(); // the ticked rows, in the order listed
  readonly dismiss = output<void>();

  protected readonly cats = inject(CategoriesService);
  private readonly accounts = inject(AccountsService);

  private byHand(t: Transaction): boolean {
    return (this.kind() === 'person' ? t.person_source : t.category_source) === 'manual';
  }

  protected readonly free = computed(() => this.similar().items.filter((t) => !this.byHand(t)));
  protected readonly hand = computed(() => this.similar().items.filter((t) => this.byHand(t)));
  // A new list (after the rows changed meanwhile) starts with every ordinary row ticked and none set by hand.
  protected readonly picked = linkedSignal<Transaction[], ReadonlySet<number>>({
    source: this.free,
    computation: (rows) => new Set(rows.map((i) => i.id)),
  });
  protected readonly allPicked = computed(() => this.free().every((t) => this.picked().has(t.id)));
  private readonly accountNames = computed(() => new Map(this.accounts.accounts().map((a) => [a.id, a.name])));
  private readonly safe = viewChild<ElementRef<HTMLButtonElement>>('safe');

  constructor() {
    // The panel's safe choice is "only this row", so that is where the focus goes.
    effect(() => this.safe()?.nativeElement.focus());
  }

  protected accountName(id: number): string {
    return this.accountNames().get(id) ?? 'Account ' + id;
  }

  protected plural(n: number): string {
    return n === 1 ? 'row' : 'rows';
  }

  protected toggle(id: number) {
    this.picked.update((s) => {
      const next = new Set(s);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  }

  // Only the ordinary rows: one set by hand is ticked on purpose, row by row.
  protected toggleAll() {
    const all = this.allPicked();
    this.picked.update((s) => {
      const next = new Set(s);
      for (const t of this.free()) {
        if (all) next.delete(t.id);
        else next.add(t.id);
      }
      return next;
    });
  }

  protected send() {
    if (this.busy()) return;
    const ticked = (rows: Transaction[]) => rows.map((i) => i.id).filter((id) => this.picked().has(id));
    const ids = ticked(this.free());
    const handSetIds = ticked(this.hand());
    if (ids.length + handSetIds.length > 0) this.apply.emit({ ids, handSetIds });
  }
}
