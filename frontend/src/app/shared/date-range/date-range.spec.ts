import { Dialog } from '@angular/cdk/dialog';
import { readFileSync } from 'node:fs';
import { Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { flat, tick } from '../../testing/dialog-helpers';
import { Period } from '../period';
import { DateRange } from './date-range';

@Component({
  imports: [DateRange],
  template: `<app-date-range
    [from]="from()"
    [to]="to()"
    [today]="today"
    [first]="first()"
    [clearable]="clearable()"
    (changed)="got.push($event)"
  />`,
})
class Host {
  readonly from = signal('2026-10-01');
  readonly to = signal('2026-10-27');
  readonly first = signal<string | null>('2025-11-01');
  readonly clearable = signal(false);
  readonly today = '2026-10-27';
  readonly got: Period[] = [];
}

describe('DateRange', () => {
  let host: Host;
  let root: HTMLElement;
  let redraw: () => void;

  const control = (name: string) => root.querySelector<HTMLButtonElement>(`[data-${name}]`)!;
  const popup = () => document.querySelector<HTMLElement>('app-date-range-picker');
  const day = (iso: string) =>
    popup()!.querySelector<HTMLButtonElement>(`button[data-d="${iso}"]`)!;
  const apply = () => popup()!.querySelector<HTMLButtonElement>('button[type="submit"]')!;
  const message = () => flat(popup()!.querySelector('.msg'));
  const open = () => {
    control('open').click();
    tick();
  };
  const later = () => new Promise((resolve) => setTimeout(resolve));

  beforeEach(() => {
    const fixture = TestBed.createComponent(Host);
    host = fixture.componentInstance;
    fixture.detectChanges();
    root = fixture.nativeElement as HTMLElement;
    redraw = () => fixture.detectChanges();
  });

  afterEach(() => TestBed.inject(Dialog).closeAll());

  describe('the button', () => {
    it('says the range and which quick range it is', () => {
      expect(flat(control('label'))).toBe('1–27 Oct 2026');
      expect(flat(control('preset'))).toBe('This month');
    });

    it('names no quick range for days picked by hand', () => {
      host.from.set('2026-10-05');
      host.to.set('2026-10-20');
      redraw();
      expect(flat(control('label'))).toBe('5–20 Oct 2026');
      expect(flat(control('preset'))).toBe('');
    });

    it('is marked as the current period while the range holds today', () => {
      expect(control('open').hasAttribute('data-current')).toBe(true);
    });

    it('is not marked for a past range or for all dates', () => {
      host.from.set('2026-09-01');
      host.to.set('2026-09-30');
      redraw();
      expect(control('open').hasAttribute('data-current')).toBe(false);
      host.from.set('');
      host.to.set('');
      redraw();
      expect(control('open').hasAttribute('data-current')).toBe(false);
    });

    it('tints the current period in the accent colours', () => {
      const css = readFileSync(
        `${process.cwd()}/src/app/shared/date-range/date-range.scss`,
        'utf8',
      );
      const rule = css.match(/&\[data-current\]\s*\{([^}]*)\}/)?.[1] ?? '';
      expect(rule).toContain('border-color: var(--ft-accent-edge)');
      expect(rule).toContain('background: var(--ft-accent-tint)');
      expect(rule).toContain('color: var(--ft-accent)');
    });

    it('is a button that opens a dialog and says what it chooses', () => {
      expect(control('open').getAttribute('aria-haspopup')).toBe('dialog');
      expect(control('open').getAttribute('aria-label')).toBe('1–27 Oct 2026 This month. Change dates');
    });

    it('keeps one width, so the arrows stay where they are for every quick range', () => {
      const css = readFileSync(
        `${process.cwd()}/src/app/shared/date-range/date-range.scss`,
        'utf8',
      );
      expect(css).toMatch(/\.range-btn\s*\{[^}]*\n\s*width:\s*364px/);
    });
  });

  describe('the arrows', () => {
    it('have nothing after today', () => {
      expect(control('next').disabled).toBe(true);
      expect(control('prev').disabled).toBe(false);
    });

    it('go to the month before, then back', () => {
      control('prev').click();
      expect(host.got).toEqual([{ from: '2026-09-01', to: '2026-09-30' }]);
    });

    it('have nothing before the first statement', () => {
      host.from.set('2025-11-01');
      host.to.set('2025-11-30');
      redraw();
      expect(control('prev').disabled).toBe(true);
      expect(control('next').disabled).toBe(false);
    });

    it('name the direction', () => {
      expect(control('prev').getAttribute('aria-label')).toBe('Earlier dates');
      expect(control('next').getAttribute('aria-label')).toBe('Later dates');
    });
  });

  describe('the popup', () => {
    it('lists the seven quick ranges and marks the one in use', () => {
      open();
      const options = [...popup()!.querySelectorAll<HTMLElement>('.presets button')];
      expect(options.map((o) => flat(o.querySelector('span')))).toEqual([
        'This month',
        'Last month',
        'Last 3 months',
        'Last quarter',
        'This financial year',
        'This year',
        'Last 12 months',
      ]);
      expect(options.filter((o) => o.getAttribute('aria-pressed') === 'true')).toHaveLength(1);
      expect(options[0].getAttribute('aria-pressed')).toBe('true');
    });

    it('a quick range applies at once and closes', () => {
      open();
      [...popup()!.querySelectorAll<HTMLElement>('.presets button')][1].click();
      tick();
      expect(host.got).toEqual([{ from: '2026-09-01', to: '2026-09-30' }]);
      expect(popup()).toBeNull();
    });

    it('shows the days of the range in the calendar and the month of its end', () => {
      open();
      expect(flat(popup()!.querySelector('.cal-title'))).toBe('October 2026');
      expect(day('2026-10-01').getAttribute('aria-selected')).toBe('true');
      expect(day('2026-10-14').getAttribute('aria-selected')).toBe('true');
      expect(day('2026-09-30').getAttribute('aria-selected')).toBe('false');
    });

    it('does not allow a day after today', () => {
      open();
      expect(day('2026-10-27').disabled).toBe(false);
      expect(day('2026-10-28').disabled).toBe(true);
      expect(popup()!.querySelector<HTMLButtonElement>('[data-next-month]')!.disabled).toBe(true);
    });

    it('picks the first day and then the last, and applies them', () => {
      open();
      day('2026-10-05').click();
      tick();
      day('2026-10-14').click();
      tick();
      expect(message()).toBe('10 days.');
      apply().click();
      tick();
      expect(host.got).toEqual([{ from: '2026-10-05', to: '2026-10-14' }]);
      expect(popup()).toBeNull();
    });

    it('moves the first day when a day before it is picked for the last', () => {
      open();
      day('2026-10-10').click();
      tick();
      day('2026-10-04').click();
      tick();
      expect(popup()!.querySelector('[data-end="from"]')!.textContent).toContain('04 Oct 2026');
    });

    it('asks for the last day when the first is picked after the old last day', () => {
      host.to.set('2026-10-10');
      redraw();
      open();
      day('2026-10-20').click();
      tick();
      expect(message()).toBe('Now pick the last day.');
      expect(apply().disabled).toBe(true);
    });

    it('refuses more than a year and says how long the range is', () => {
      host.first.set(null);
      redraw();
      open();
      const back = popup()!.querySelector<HTMLButtonElement>('[data-prev-month]')!;
      for (let i = 0; i < 12; i++) {
        back.click();
        tick();
      }
      day('2025-10-20').click();
      tick();
      expect(apply().disabled).toBe(true);
      expect(message()).toBe('Pick 1 year or less. This range is about 12 months.');
    });

    it('says when the days reach back before the first statement', () => {
      open();
      const back = popup()!.querySelector<HTMLButtonElement>('[data-prev-month]')!;
      for (let i = 0; i < 12; i++) {
        back.click();
        tick();
      }
      day('2025-10-27').click();
      tick();
      day('2025-11-08').click();
      tick();
      expect(message()).toBe(
        '13 days. No statements before 01 Nov 2025, so those days add nothing.',
      );
    });

    it('does not go back more than a year before the first statement', () => {
      open();
      const back = popup()!.querySelector<HTMLButtonElement>('[data-prev-month]')!;
      for (let i = 0; i < 40; i++) {
        back.click();
        tick();
      }
      expect(flat(popup()!.querySelector('.cal-title'))).toBe('November 2024');
      expect(back.disabled).toBe(true);
    });

    it('moves by keyboard: arrows by day and week, Home and End within the week', () => {
      open();
      const grid = popup()!.querySelector('[role="grid"]')!;
      const press = (key: string, from: string) => {
        day(from).dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true }));
        tick();
      };
      press('ArrowRight', '2026-10-27');
      expect(document.activeElement).toBe(day('2026-10-27'));
      press('ArrowLeft', '2026-10-27');
      expect(document.activeElement).toBe(day('2026-10-26'));
      press('ArrowUp', '2026-10-26');
      expect(document.activeElement).toBe(day('2026-10-19'));
      press('Home', '2026-10-19');
      expect(document.activeElement).toBe(day('2026-10-18'));
      press('End', '2026-10-18');
      expect(document.activeElement).toBe(day('2026-10-24'));
      expect(grid.querySelectorAll('button[tabindex="0"]')).toHaveLength(1);
    });

    it('offers the quick ranges as a toolbar of buttons that press to apply, so an arrow key only moves focus', () => {
      open();
      const bar = popup()!.querySelector('.presets')!;
      expect(bar.getAttribute('role')).toBe('toolbar');
      expect(bar.getAttribute('aria-orientation')).toBe('vertical');
      expect(popup()!.querySelector('.presets [role]')).toBeNull();
      const first = popup()!.querySelector<HTMLElement>('.presets button')!;
      first.focus();
      first.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }));
      expect(popup()).not.toBeNull(); // nothing was chosen, so the popup is still open
    });

    it('moves between the quick ranges with the arrow keys', () => {
      open();
      const radios = [...popup()!.querySelectorAll<HTMLElement>('.presets button')];
      radios[0].focus();
      radios[0].dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }));
      expect(document.activeElement).toBe(radios[1]);
      radios[1].dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowUp', bubbles: true }));
      expect(document.activeElement).toBe(radios[0]);
    });

    describe('choosing a month and year', () => {
      const title = () => popup()!.querySelector<HTMLButtonElement>('[data-title]')!;
      const month = (n: number) =>
        popup()!.querySelector<HTMLButtonElement>(`[data-month="${n}"]`)!;
      const prev = () => popup()!.querySelector<HTMLButtonElement>('[data-prev-month]')!;
      const next = () => popup()!.querySelector<HTMLButtonElement>('[data-next-month]')!;
      const openMonths = () => {
        open();
        title().click();
        tick();
      };

      it('shows the month and year as a button that swaps the days for the twelve months', () => {
        open();
        expect(flat(title())).toBe('October 2026');
        expect(title().getAttribute('aria-expanded')).toBe('false');
        expect(popup()!.querySelector('[role="grid"]')).not.toBeNull();
        title().click();
        tick();
        expect(title().getAttribute('aria-expanded')).toBe('true');
        expect(flat(title())).toBe('2026');
        expect(popup()!.querySelector('[role="grid"]')).toBeNull();
        expect([...popup()!.querySelectorAll('[data-month]')].map((m) => flat(m))).toEqual([
          'Jan',
          'Feb',
          'Mar',
          'Apr',
          'May',
          'Jun',
          'Jul',
          'Aug',
          'Sep',
          'Oct',
          'Nov',
          'Dec',
        ]);
      });

      it('marks the month being viewed and leaves out the months after today', () => {
        openMonths();
        expect(month(10).getAttribute('aria-pressed')).toBe('true');
        expect(month(9).getAttribute('aria-pressed')).toBe('false');
        expect(month(10).disabled).toBe(false);
        expect(month(11).disabled).toBe(true);
        expect(month(12).disabled).toBe(true);
      });

      it('goes a year back and forward with the arrows, and not past today', () => {
        openMonths();
        expect(next().disabled).toBe(true);
        expect(prev().getAttribute('aria-label')).toBe('Previous year');
        prev().click();
        tick();
        expect(flat(title())).toBe('2025');
        expect(month(12).disabled).toBe(false);
        expect(next().disabled).toBe(false);
        next().click();
        tick();
        expect(flat(title())).toBe('2026');
      });

      it('goes back to a year before the first statement and no further', () => {
        openMonths();
        prev().click();
        tick();
        prev().click();
        tick();
        expect(flat(title())).toBe('2024');
        expect(month(10).disabled).toBe(true);
        expect(month(11).disabled).toBe(false);
        expect(prev().disabled).toBe(true);
      });

      it('shows that month of that year at once, with its first day ready for the keyboard', () => {
        openMonths();
        prev().click();
        tick();
        month(3).click();
        tick();
        expect(flat(popup()!.querySelector('.cal-title'))).toBe('March 2025');
        expect(popup()!.querySelector('[role="grid"]')).not.toBeNull();
        expect(title().getAttribute('aria-expanded')).toBe('false');
        expect(day('2025-03-01').tabIndex).toBe(0);
        expect(prev().getAttribute('aria-label')).toBe('Previous month');
      });

      it('goes back to the days when the title is pressed again, in the month it was', () => {
        openMonths();
        title().click();
        tick();
        expect(flat(title())).toBe('October 2026');
        expect(popup()!.querySelector('[role="grid"]')).not.toBeNull();
      });

      it('lets a range be picked across years', () => {
        host.first.set(null);
        redraw();
        openMonths();
        prev().click();
        tick();
        month(12).click();
        tick();
        day('2025-12-20').click();
        tick();
        title().click();
        tick();
        next().click();
        tick();
        month(1).click();
        tick();
        day('2026-01-10').click();
        tick();
        expect(message()).toBe('22 days.');
        apply().click();
        tick();
        expect(host.got).toEqual([{ from: '2025-12-20', to: '2026-01-10' }]);
      });
    });

    it('Cancel closes without a change, and the focus goes back to the button', async () => {
      control('open').focus();
      open();
      [...popup()!.querySelectorAll('button')]
        .find((b) => b.textContent?.trim() === 'Cancel')!
        .click();
      tick();
      await later();
      expect(host.got).toEqual([]);
      expect(popup()).toBeNull();
      expect(document.activeElement).toBe(control('open'));
    });
  });

  describe('with no dates chosen', () => {
    beforeEach(() => {
      host.from.set('');
      host.to.set('');
      host.clearable.set(true);
      redraw();
    });

    it('says All dates, names no quick range and has no arrows', () => {
      expect(flat(control('label'))).toBe('All dates');
      expect(flat(control('preset'))).toBe('');
      expect(control('open').getAttribute('aria-label')).toBe('All dates. Change dates');
      expect(control('prev').disabled).toBe(true);
      expect(control('next').disabled).toBe(true);
    });

    it('opens the picker on the month of today with nothing picked and nothing to apply', () => {
      open();
      expect(flat(popup()!.querySelector('.cal-title'))).toBe('October 2026');
      expect(popup()!.querySelector('[data-end="from"]')!.textContent).toContain('Pick a day');
      expect(popup()!.querySelector('[data-end="to"]')!.textContent).toContain('Pick a day');
      expect(popup()!.querySelectorAll('button[aria-selected="true"]')).toHaveLength(0);
      expect(message()).toBe('Pick the first day.');
      expect(apply().disabled).toBe(true);
    });

    it('marks All dates as the one in use, and the quick ranges as none', () => {
      open();
      const options = [...popup()!.querySelectorAll<HTMLElement>('.presets button')];
      expect(options).toHaveLength(8);
      expect(
        options.filter((o) => o.getAttribute('aria-pressed') === 'true').map((o) => flat(o)),
      ).toEqual(['All dates']);
    });

    it('picks two days and applies them', () => {
      open();
      day('2026-10-05').click();
      tick();
      expect(message()).toBe('Now pick the last day.');
      day('2026-10-14').click();
      tick();
      apply().click();
      tick();
      expect(host.got).toEqual([{ from: '2026-10-05', to: '2026-10-14' }]);
    });

    it('a quick range applies at once', () => {
      open();
      [...popup()!.querySelectorAll<HTMLElement>('.presets button')][1].click();
      tick();
      expect(host.got).toEqual([{ from: '2026-09-01', to: '2026-09-30' }]);
    });
  });

  describe('taking the range off', () => {
    it('offers All dates only when the page asks for it, so the Dashboard does not get it', () => {
      open();
      expect(popup()!.querySelectorAll('.presets button')).toHaveLength(7);
      expect(flat(popup()!)).not.toContain('All dates');
    });

    it('hands back an empty range when All dates is chosen', () => {
      host.clearable.set(true);
      redraw();
      open();
      const options = [...popup()!.querySelectorAll<HTMLElement>('.presets button')];
      expect(flat(options[7])).toBe('All dates');
      expect(options[7].getAttribute('aria-pressed')).toBe('false');
      options[7].click();
      tick();
      expect(host.got).toEqual([{ from: '', to: '' }]);
    });
  });
});
