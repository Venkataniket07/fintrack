import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { formatInr } from './inr';

export type MoneyTone = 'income' | 'expense' | 'none';

// An amount in integer paise. The sign is part of the text, so colour is never the only signal.
@Component({
  selector: 'app-money',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { class: 'ft-amount', '[attr.data-tone]': 'tone()' },
  styles: `
    :host([data-tone='income']) {
      color: var(--ft-income);
    }
    :host([data-tone='expense']) {
      color: var(--ft-expense);
    }
  `,
  template: '{{ text() }}',
})
export class Money {
  readonly paise = input.required<number | null>();
  readonly tone = input<MoneyTone>('none');
  readonly signed = input(false);
  readonly whole = input(false);

  protected readonly text = computed(() =>
    formatInr(this.paise(), { signed: this.signed(), whole: this.whole() }),
  );
}
