import { DOCUMENT } from '@angular/common';
import {
  DestroyRef,
  Directive,
  ElementRef,
  afterEveryRender,
  afterNextRender,
  inject,
} from '@angular/core';

const CHEVRON = 'M6 9l6 6 6-6';
const CHECK = 'M5 12.5l4.5 4.5L19 7.5';
const SVG = 'http://www.w3.org/2000/svg';

let counter = 0;

// A <select> drawn in the app's style: a button that shows the choice and a list that opens under it. The native select
// stays in the page, hidden, and keeps the value, so the component reads it and listens for `change` as before. With
// `multiple` the list stays open while options are ticked, and the button says how many are chosen; `data-placeholder`
// is what it says when none are.
@Directive({ selector: 'select', host: { class: 'sel-native' } })
export class Dropdown {
  private readonly select = inject<ElementRef<HTMLSelectElement>>(ElementRef).nativeElement;
  private readonly doc = inject(DOCUMENT);
  private button?: HTMLButtonElement;
  private list?: HTMLDivElement;
  private label?: HTMLSpanElement;
  private active = 0;
  private typed = '';
  private typedAt = 0;
  private readonly native =
    typeof HTMLElement !== 'undefined' && 'showPopover' in HTMLElement.prototype;

  constructor() {
    const select = this.select;
    // A label, or a script that focuses the select, lands on the button instead.
    select.focus = (options?: FocusOptions) =>
      this.button ? this.button.focus(options) : HTMLElement.prototype.focus.call(select, options);

    afterNextRender(() => this.mount());
    afterEveryRender(() => this.sync());
    inject(DestroyRef).onDestroy(() => {
      this.button?.remove();
      this.list?.remove();
    });
  }

  private get open(): boolean {
    const list = this.list;
    if (!list) return false;
    return this.native ? list.matches(':popover-open') : !list.hidden;
  }

  private mount() {
    const select = this.select;
    if (this.button || !select.parentNode) return;
    const id = `dropdown-${++counter}`;
    const button = this.doc.createElement('button');
    button.type = 'button';
    button.className = 'sel-btn';
    button.setAttribute('aria-haspopup', 'listbox');
    button.setAttribute('aria-expanded', 'false');
    button.setAttribute('aria-controls', id);
    this.label = this.doc.createElement('span');
    button.append(this.label, this.icon(CHEVRON, 'chev'));

    const list = this.doc.createElement('div');
    list.id = id;
    list.className = 'sel-list';
    list.setAttribute('role', 'listbox');
    list.tabIndex = -1;
    if (select.multiple) list.setAttribute('aria-multiselectable', 'true');
    if (this.native) list.setAttribute('popover', 'auto');
    else list.hidden = true;

    this.button = button;
    this.list = list;
    select.after(button, list);

    button.addEventListener('click', () => (this.open ? this.close() : this.show()));
    button.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        this.show();
      }
    });
    list.addEventListener('toggle', (e) => {
      button.setAttribute('aria-expanded', String((e as ToggleEvent).newState === 'open'));
    });
    list.addEventListener('click', (e) => {
      const option = (e.target as Element).closest('.opt');
      if (option) this.choose(this.items().indexOf(option as HTMLElement));
    });
    list.addEventListener('mousemove', (e) => {
      const option = (e.target as Element).closest('.opt');
      if (option && !option.classList.contains('active'))
        this.mark(this.items().indexOf(option as HTMLElement));
    });
    list.addEventListener('keydown', (e) => this.keys(e));
    this.sync();
  }

  private icon(path: string, name: string): SVGSVGElement {
    const svg = this.doc.createElementNS(SVG, 'svg');
    svg.setAttribute('class', `ico ${name}`);
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    const p = this.doc.createElementNS(SVG, 'path');
    p.setAttribute('d', path);
    svg.append(p);
    return svg;
  }

  // What the button says, from the select as it is now; runs after every render because the component sets the select's
  // value and options without an event.
  private sync() {
    const { select, button, label } = this;
    if (!button || !label) return;
    const chosen = [...select.selectedOptions];
    let text = chosen.map((o) => this.text(o)).join(', ');
    if (select.multiple) {
      text =
        chosen.length === 0
          ? (select.dataset['placeholder'] ?? '')
          : chosen.length === 1
            ? text
            : `${chosen.length} selected`;
    }
    if (label.textContent !== text) label.textContent = text;
    label.classList.toggle('placeholder', select.multiple && chosen.length === 0);
    const name =
      select.getAttribute('aria-label') ??
      this.doc.querySelector(`label[for="${select.id}"]`)?.textContent?.trim();
    const full = name ? `${name}: ${text || 'none'}` : text;
    if (button.getAttribute('aria-label') !== full) button.setAttribute('aria-label', full);
    if (button.disabled !== select.disabled) button.disabled = select.disabled;
    const invalid = select.getAttribute('aria-invalid');
    if (invalid) button.setAttribute('aria-invalid', invalid);
    else button.removeAttribute('aria-invalid');
  }

  private text(o: HTMLOptionElement): string {
    return (o.textContent ?? '').replace(/\s+/g, ' ').trim();
  }

  private items(): HTMLElement[] {
    return [...(this.list?.querySelectorAll<HTMLElement>('.opt') ?? [])];
  }

  private build() {
    const list = this.list!;
    const id = list.id;
    list.replaceChildren(
      ...[...this.select.options].map((o, i) => {
        const row = this.doc.createElement('div');
        row.className = 'opt';
        row.id = `${id}-${i}`;
        row.setAttribute('role', 'option');
        row.setAttribute('aria-selected', String(o.selected));
        if (o.disabled) row.setAttribute('aria-disabled', 'true');
        const span = this.doc.createElement('span');
        span.textContent = this.text(o);
        row.append(span, this.icon(CHECK, 'tick'));
        return row;
      }),
    );
  }

  // Under the button, or above it when there is not room below; at least as wide as the button.
  private place() {
    const list = this.list!;
    const r = this.button!.getBoundingClientRect();
    const width = Math.max(r.width, 240);
    const below = innerHeight - r.bottom - 8;
    const top =
      below >= list.offsetHeight || r.top < list.offsetHeight
        ? r.bottom + 6
        : r.top - list.offsetHeight - 6;
    Object.assign(list.style, {
      position: 'fixed',
      inset: 'auto',
      top: `${Math.max(8, top)}px`,
      left: `${Math.max(8, Math.min(r.left, innerWidth - width - 8))}px`,
      width: `${width}px`,
    });
  }

  private show() {
    const { select, list, button } = this;
    if (!list || !button || select.disabled) return;
    this.build();
    if (this.native) list.showPopover();
    else {
      list.hidden = false;
      button.setAttribute('aria-expanded', 'true');
    }
    this.place();
    this.mark(Math.max(0, select.selectedIndex));
    list.focus({ preventScroll: true });
  }

  private close(refocus = true) {
    const { list, button } = this;
    if (!list || !button) return;
    if (this.native) {
      if (list.matches(':popover-open')) list.hidePopover();
    } else {
      list.hidden = true;
      button.setAttribute('aria-expanded', 'false');
    }
    if (refocus) button.focus();
  }

  private mark(i: number) {
    const items = this.items();
    if (items.length === 0) return;
    this.active = Math.max(0, Math.min(items.length - 1, i));
    items.forEach((x, k) => x.classList.toggle('active', k === this.active));
    this.list!.setAttribute('aria-activedescendant', items[this.active].id);
    items[this.active].scrollIntoView?.({ block: 'nearest' });
  }

  private choose(i: number) {
    const select = this.select;
    const option = select.options[i];
    if (!option || option.disabled) return;
    if (select.multiple) {
      option.selected = !option.selected;
      this.items()[i]?.setAttribute('aria-selected', String(option.selected));
      select.dispatchEvent(new Event('change', { bubbles: true }));
      this.sync();
      return;
    }
    this.close();
    if (select.selectedIndex !== i) {
      select.selectedIndex = i;
      select.dispatchEvent(new Event('change', { bubbles: true }));
    }
    this.sync();
  }

  private keys(e: KeyboardEvent) {
    const n = this.items().length;
    const k = e.key;
    if (k === 'ArrowDown') this.mark(this.active + 1);
    else if (k === 'ArrowUp') this.mark(this.active - 1);
    else if (k === 'Home') this.mark(0);
    else if (k === 'End') this.mark(n - 1);
    else if (k === 'Enter' || k === ' ') this.choose(this.active);
    else if (k === 'Escape') this.close();
    else if (k === 'Tab') {
      this.close(false);
      return;
    } else if (k.length === 1 && !e.ctrlKey && !e.metaKey) {
      const now = Date.now();
      this.typed = now - this.typedAt > 600 ? k.toLowerCase() : this.typed + k.toLowerCase();
      this.typedAt = now;
      const found = [...this.select.options].findIndex((o) =>
        this.text(o).toLowerCase().startsWith(this.typed),
      );
      if (found >= 0) this.mark(found);
    } else return;
    e.preventDefault();
    e.stopPropagation();
  }
}
