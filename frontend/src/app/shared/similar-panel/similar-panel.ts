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
import { SimilarRows } from '../../models/transaction';
import { IsoDatePipe } from '../date';
import { Money } from '../money';

// "Also apply this to N similar rows?": the rows that look like the one the user just changed, all ticked.
// Nothing is sent until the user applies, and only the ticked rows are. Serves both a category and a person.
@Component({
  selector: 'app-similar-panel',
  imports: [IsoDatePipe, Money],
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
  readonly apply = output<number[]>(); // the ticked rows, in the order listed
  readonly dismiss = output<void>();

  protected readonly cats = inject(CategoriesService);
  private readonly accounts = inject(AccountsService);

  // A new list (after the rows changed meanwhile) starts with every row ticked.
  protected readonly picked = linkedSignal<SimilarRows, ReadonlySet<number>>({
    source: this.similar,
    computation: (s) => new Set(s.items.map((i) => i.id)),
  });
  protected readonly allPicked = computed(() => this.similar().items.length === this.picked().size);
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

  protected toggleAll() {
    this.picked.set(this.allPicked() ? new Set() : new Set(this.similar().items.map((i) => i.id)));
  }

  protected send() {
    if (this.busy()) return;
    const ids = this.similar()
      .items.map((i) => i.id)
      .filter((id) => this.picked().has(id));
    if (ids.length > 0) this.apply.emit(ids);
  }
}
