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
    <select id="people" aria-label="Person" (change)="changed.set($any($event.target).value)">
      <option value="">None</option>
      <option value="1">Asha Rao</option>
      <option value="2">Ravi Kumar</option>
      <option value="3">Meera Nair</option>
      <option value="4">Test Landlord</option>
      <option value="5">Kiran Rao</option>
      <option value="6">Sunita Verma</option>
      <option value="7">Imran Sheikh</option>
      <option value="8">Neha Kapoor Rao</option>
      <option value="new">New person…</option>
    </select>
    <select id="forced" aria-label="Category" data-search="on">
      <option value="a">Food</option>
      <option value="b">Rent</option>
    </select>
    <select id="quiet" aria-label="Kind" data-search="off">
      <option value="1">One</option>
      <option value="2">Two</option>
      <option value="3">Three</option>
      <option value="4">Four</option>
      <option value="5">Five</option>
      <option value="6">Six</option>
      <option value="7">Seven</option>
      <option value="8">Eight</option>
      <option value="9">Nine</option>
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
      expect(list('many').querySelector('[role="listbox"]')?.getAttribute('aria-multiselectable')).toBe('true');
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

  describe('the search box', () => {
    const box = (id: string) => list(id).querySelector<HTMLInputElement>('input.sel-search');
    const type = (id: string, text: string) => {
      const input = box(id)!;
      input.value = text;
      input.dispatchEvent(new Event('input', { bubbles: true }));
    };
    const shown = (id: string) =>
      options(id)
        .filter((o) => !o.hidden)
        .map((o) => o.textContent?.trim());

    it('is not there for a short list', () => {
      button('one').click();
      expect(box('one')).toBeNull();
    });

    it('is there for a long list, takes focus, and is named after the select', () => {
      button('people').click();
      expect(box('people')).not.toBeNull();
      expect(document.activeElement).toBe(box('people'));
      expect(box('people')!.getAttribute('aria-label')).toBe('Search Person');
    });

    it('is there for a short list that asks for it, and not for a long one that opts out', () => {
      button('forced').click();
      expect(box('forced')).not.toBeNull();
      button('quiet').click();
      expect(box('quiet')).toBeNull();
    });

    it('keeps only the options with every typed word, in any order, ignoring case', () => {
      button('people').click();
      type('people', 'rao');
      expect(shown('people')).toEqual(['Asha Rao', 'Kiran Rao', 'Neha Kapoor Rao']);
      type('people', 'RAO neha');
      expect(shown('people')).toEqual(['Neha Kapoor Rao']);
    });

    it('lists the options that start with the typed word first, then those with a word that does, then the rest', () => {
      button('people').click();
      type('people', 'ra');
      expect(shown('people')).toEqual(['Ravi Kumar', 'Asha Rao', 'Kiran Rao', 'Neha Kapoor Rao', 'Meera Nair', 'Imran Sheikh']);
      key(box('people')!, 'Enter');
      expect(select('people').value).toBe('2');
    });

    it('puts the options back in their own order when the text is cleared', () => {
      button('people').click();
      type('people', 'ra');
      type('people', '');
      expect(shown('people')[0]).toBe('None');
      expect(shown('people')[1]).toBe('Asha Rao');
    });

    it('says when nothing matches, and brings every option back when the text is cleared', () => {
      button('people').click();
      type('people', 'zzz');
      expect(shown('people')).toEqual([]);
      expect(list('people').querySelector('.sel-empty')?.textContent?.trim()).toBe('No matches');
      type('people', '');
      expect(shown('people').length).toBe(10);
      expect(list('people').querySelector('.sel-empty')).toBeNull();
    });

    it('chooses the first match with Enter, and the arrow keys move within the matches', () => {
      button('people').click();
      type('people', 'rao');
      key(box('people')!, 'ArrowDown');
      key(box('people')!, 'Enter');
      expect(select('people').value).toBe('5');
      expect(fixture.componentInstance.changed()).toBe('5');
      expect(button('people').getAttribute('aria-expanded')).toBe('false');
      button('people').click();
      type('people', 'asha');
      key(box('people')!, 'Enter');
      expect(select('people').value).toBe('1');
    });

    it('types letters and spaces into the box instead of jumping or choosing', () => {
      button('people').click();
      type('people', 'meera');
      const space = new KeyboardEvent('keydown', { key: ' ', bubbles: true, cancelable: true });
      box('people')!.dispatchEvent(space);
      expect(space.defaultPrevented).toBe(false);
      const letter = new KeyboardEvent('keydown', { key: 'r', bubbles: true, cancelable: true });
      box('people')!.dispatchEvent(letter);
      expect(letter.defaultPrevented).toBe(false);
      expect(select('people').value).toBe('');
    });

    it('clears the text on the first Escape and closes on the second', () => {
      button('people').click();
      type('people', 'asha');
      key(box('people')!, 'Escape');
      expect(box('people')!.value).toBe('');
      expect(shown('people').length).toBe(10);
      expect(button('people').getAttribute('aria-expanded')).toBe('true');
      key(box('people')!, 'Escape');
      expect(button('people').getAttribute('aria-expanded')).toBe('false');
    });

    it('starts again from the whole list each time it opens, with the chosen option marked', () => {
      button('people').click();
      type('people', 'asha');
      key(box('people')!, 'Enter');
      button('people').click();
      expect(box('people')!.value).toBe('');
      expect(shown('people').length).toBe(10);
      expect(options('people').find((o) => o.getAttribute('aria-selected') === 'true')?.textContent?.trim()).toBe('Asha Rao');
    });

    it('chooses the option that was clicked among the matches, not the one at that position in the whole list', () => {
      button('people').click();
      type('people', 'kapoor');
      options('people').filter((o) => !o.hidden)[0].click();
      expect(select('people').value).toBe('8');
    });
  });
});
