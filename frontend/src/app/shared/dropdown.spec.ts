import { Component, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Dropdown } from './dropdown';

@Component({
  imports: [Dropdown],
  template: `
    <label for="one">Account</label>
    <select id="one" [disabled]="off()" (change)="changed.set($any($event.target).value)">
      <option value="">All accounts</option>
      <option value="1" selected>Test Savings</option>
      <option value="2">Test Wallet</option>
      <option value="3" disabled>Test Closed</option>
    </select>
    <select
      id="many"
      multiple
      aria-label="Payees"
      data-placeholder="Choose payees"
      (change)="ticked.set(count())"
    >
      <option value="a">Test Shop One</option>
      <option value="b">Test Shop Two</option>
      <option value="c">Test Shop Three</option>
    </select>
  `,
})
class Host {
  readonly off = signal(false);
  readonly changed = signal('');
  readonly ticked = signal(0);
  count() {
    return document.querySelectorAll<HTMLOptionElement>('#many option:checked').length;
  }
}

describe('Dropdown', () => {
  let fixture: ComponentFixture<Host>;
  const root = () => fixture.nativeElement as HTMLElement;
  const select = (id: string) => root().querySelector<HTMLSelectElement>(`#${id}`)!;
  const button = (id: string) => select(id).nextElementSibling as HTMLButtonElement;
  const list = (id: string) => button(id).nextElementSibling as HTMLElement;
  const options = (id: string) => [...list(id).querySelectorAll<HTMLElement>('.opt')];
  const key = (el: Element, k: string) =>
    el.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true }));

  beforeEach(() => {
    fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
  });

  it('draws a button that shows the chosen option, and keeps the native select hidden', () => {
    expect(select('one').classList).toContain('sel-native');
    expect(button('one').textContent?.trim()).toBe('Test Savings');
    expect(button('one').getAttribute('aria-label')).toBe('Account: Test Savings');
    expect(button('one').getAttribute('aria-expanded')).toBe('false');
  });

  it('opens a list of the options, with the chosen one marked and a disabled one that cannot be chosen', () => {
    button('one').click();
    expect(button('one').getAttribute('aria-expanded')).toBe('true');
    expect(options('one').map((o) => o.textContent?.trim())).toEqual([
      'All accounts',
      'Test Savings',
      'Test Wallet',
      'Test Closed',
    ]);
    expect(options('one').map((o) => o.getAttribute('aria-selected'))).toEqual([
      'false',
      'true',
      'false',
      'false',
    ]);
    options('one')[3].click();
    expect(select('one').value).toBe('1');
  });

  it('sets the native value and fires change when an option is clicked, then closes', () => {
    button('one').click();
    options('one')[2].click();
    fixture.detectChanges();
    expect(select('one').value).toBe('2');
    expect(fixture.componentInstance.changed()).toBe('2');
    expect(button('one').textContent?.trim()).toBe('Test Wallet');
    expect(button('one').getAttribute('aria-expanded')).toBe('false');
  });

  it('follows the arrow keys and Enter, and Escape closes without a change', () => {
    button('one').click();
    key(list('one'), 'ArrowDown');
    key(list('one'), 'Enter');
    expect(select('one').value).toBe('2');
    button('one').click();
    key(list('one'), 'ArrowUp');
    key(list('one'), 'Escape');
    expect(select('one').value).toBe('2');
    expect(button('one').getAttribute('aria-expanded')).toBe('false');
  });

  it('jumps to the option that starts with what is typed', () => {
    button('one').click();
    key(list('one'), 'a');
    key(list('one'), 'Enter');
    expect(select('one').value).toBe('');
  });

  it('follows a value or a disabled state the component sets without an event', () => {
    select('one').value = '2';
    fixture.componentInstance.off.set(true);
    fixture.detectChanges();
    expect(button('one').textContent?.trim()).toBe('Test Wallet');
    expect(button('one').disabled).toBe(true);
  });

  it('takes focus for the select', () => {
    select('one').focus();
    expect(document.activeElement).toBe(button('one'));
  });

  describe('with several choices', () => {
    it('says what to do when nothing is ticked', () => {
      expect(button('many').textContent?.trim()).toBe('Choose payees');
    });

    it('ticks and unticks options and stays open, firing change each time', () => {
      button('many').click();
      options('many')[0].click();
      options('many')[2].click();
      expect(list('many').getAttribute('aria-multiselectable')).toBe('true');
      expect(button('many').getAttribute('aria-expanded')).toBe('true');
      expect([...select('many').selectedOptions].map((o) => o.value)).toEqual(['a', 'c']);
      expect(fixture.componentInstance.ticked()).toBe(2);
      expect(button('many').textContent?.trim()).toBe('2 selected');
      options('many')[2].click();
      expect(button('many').textContent?.trim()).toBe('Test Shop One');
    });

    it('ticks the active option with Space', () => {
      button('many').click();
      key(list('many'), 'ArrowDown');
      key(list('many'), ' ');
      expect([...select('many').selectedOptions].map((o) => o.value)).toEqual(['b']);
    });
  });
});
