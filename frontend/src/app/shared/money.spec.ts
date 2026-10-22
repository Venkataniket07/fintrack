import { Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Money, MoneyTone } from './money';

@Component({
  imports: [Money],
  template: `<app-money [paise]="paise()" [tone]="tone()" [signed]="signed()" [whole]="whole()" />`,
})
class Host {
  readonly paise = signal<number | null>(-1800000);
  readonly tone = signal<MoneyTone>('expense');
  readonly signed = signal(false);
  readonly whole = signal(false);
}

describe('Money', () => {
  function render() {
    const fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
    const el = () => (fixture.nativeElement as HTMLElement).querySelector('app-money')!;
    return { fixture, el };
  }

  it('renders the formatted amount with its sign', () => {
    const { el } = render();
    expect(el().textContent).toBe('−₹18,000.00');
    expect(el().getAttribute('data-tone')).toBe('expense');
  });

  it('follows the options and the value', () => {
    const { fixture, el } = render();
    fixture.componentInstance.paise.set(8500000);
    fixture.componentInstance.signed.set(true);
    fixture.componentInstance.whole.set(true);
    fixture.componentInstance.tone.set('income');
    fixture.detectChanges();
    expect(el().textContent).toBe('+₹85,000');
    expect(el().getAttribute('data-tone')).toBe('income');
  });

  it('shows a dash for a missing amount', () => {
    const { fixture, el } = render();
    fixture.componentInstance.paise.set(null);
    fixture.detectChanges();
    expect(el().textContent).toBe('—');
  });
});
