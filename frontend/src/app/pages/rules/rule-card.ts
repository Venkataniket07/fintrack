import { ChangeDetectionStrategy, Component, computed, input, signal } from '@angular/core';
import { Rule } from '../../models/rules';
import { Badge } from '../../shared/badge';
import { Part } from './condition';

export type Mark = 'added' | 'changed' | 'removed' | 'same';

const MARK_WORD: Record<Mark, string> = {
  added: 'Added',
  changed: 'Changed',
  removed: 'Removed',
  same: '',
};
const MARK_SIGN: Record<Mark, string> = { added: '+', changed: '~', removed: '−', same: '' };

function ordinal(n: number): string {
  const teen = n % 100 >= 11 && n % 100 <= 13;
  return `${n}${teen ? 'th' : (['th', 'st', 'nd', 'rd'][n % 10] ?? 'th')}`;
}

let cards = 0;

// One rule as a sentence: where it comes in the order, what it looks for and what it gives. The buttons are the page's.
@Component({
  selector: 'li[app-rule-card]',
  imports: [Badge],
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[attr.data-mark]': "mark() === 'same' ? null : mark()" },
  styleUrl: './rule-card.scss',
  templateUrl: './rule-card.html',
})
export class RuleCard {
  readonly rule = input.required<Rule>();
  readonly words = input.required<Part[]>();
  readonly category = input.required<string>();
  readonly position = input.required<number>();
  readonly total = input.required<number>();
  readonly mark = input<Mark>('same');

  protected readonly id = `rule-card-${++cards}`;
  protected readonly open = signal<ReadonlySet<number>>(new Set());

  protected readonly markWord = computed(() => MARK_WORD[this.mark()]);
  protected readonly markSign = computed(() => MARK_SIGN[this.mark()]);
  protected readonly tried = computed(() => {
    const at = `${ordinal(this.position())} of ${this.total()}`;
    return this.mark() === 'removed' ? `Was tried ${at} in the rules in use` : `Tried ${at}`;
  });

  protected count(more: Part[]): number {
    return more.filter((p) => p.strong).length;
  }

  protected toggle(i: number) {
    this.open.update((open) => {
      const next = new Set(open);
      if (!next.delete(i)) next.add(i);
      return next;
    });
  }
}
