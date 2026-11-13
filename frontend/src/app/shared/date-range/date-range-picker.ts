import { DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  Injector,
  afterNextRender,
  computed,
  inject,
  signal,
} from '@angular/core';
import { formatIsoDate } from '../date';
import { Icon } from '../icon';
import { Period, parts, toIso } from '../period';
import {
  QuickRange,
  addDays,
  daysIn,
  monthGrid,
  quickRanges,
  rangeLabel,
  rangeProblem,
} from '../range';

export interface PickerData extends Period {
  today: string;
  first: string | null;
  clearable: boolean;
}

const WEEKDAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
const SHORT_MONTHS = [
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
];
const MONTHS = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
];

interface Day {
  iso: string;
  day: number;
  label: string;
  out: boolean;
  today: boolean;
  disabled: boolean;
  start: boolean;
  end: boolean;
  mid: boolean;
  selected: boolean;
}

// The quick ranges and a calendar in one popup: a quick range applies at once, two picked days apply with Apply.
@Component({
  selector: 'app-date-range-picker',
  imports: [Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './date-range-picker.scss',
  templateUrl: './date-range-picker.html',
})
export class DateRangePicker {
  private readonly ref = inject<DialogRef<Period>>(DialogRef);
  private readonly data = inject<PickerData>(DIALOG_DATA);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);

  protected readonly today = this.data.today;
  protected readonly quick = quickRanges(this.data.today);
  protected readonly weekdays = WEEKDAYS;
  protected readonly from = signal(this.data.from);
  protected readonly to = signal<string | null>(this.data.to || null);
  protected readonly editing = signal<'from' | 'to'>('from');
  protected readonly hover = signal<string | null>(null);
  protected readonly clearable = this.data.clearable;
  private readonly shown = this.data.to || this.today;
  protected readonly focused = signal(this.shown);
  protected readonly view = signal({ year: parts(this.shown)[0], month: parts(this.shown)[1] });

  protected readonly checked = computed(() =>
    this.data.from === ''
      ? 'all'
      : (this.quick.find((q) => q.from === this.data.from && q.to === this.data.to)?.id ?? null),
  );
  // The title is also the way to jump across years: it swaps the days for the twelve months of one year.
  protected readonly choosingMonth = signal(false);
  protected readonly year = signal(parts(this.shown)[0]);
  protected readonly title = computed(() =>
    this.choosingMonth()
      ? `${this.year()}`
      : `${MONTHS[this.view().month - 1]} ${this.view().year}`,
  );

  // Browsing goes back to a year before the first statement, and forward to the month of today.
  private readonly earliest =
    this.data.first === null ? -Infinity : this.monthIndex(this.data.first, -12);
  private readonly latest = this.monthIndex(this.today, 0);
  protected readonly canGoBack = computed(() => {
    if (this.choosingMonth()) return this.year() * 12 - 1 >= this.earliest;
    const { year, month } = this.view();
    return year * 12 + month - 1 > this.earliest;
  });
  protected readonly canGoForward = computed(() => {
    if (this.choosingMonth()) return (this.year() + 1) * 12 <= this.latest;
    const { year, month } = this.view();
    return year * 12 + month - 1 < this.latest;
  });
  protected readonly months = computed(() =>
    SHORT_MONTHS.map((label, i) => {
      const at = this.year() * 12 + i;
      return {
        n: i + 1,
        label,
        disabled: at < this.earliest || at > this.latest,
        viewed: this.year() === this.view().year && i + 1 === this.view().month,
      };
    }),
  );

  private readonly shownEnd = computed(() => {
    const h = this.hover();
    return this.editing() === 'to' && h !== null && h >= this.from() ? h : this.to();
  });

  protected readonly weeks = computed<Day[][]>(() => {
    const { year, month } = this.view();
    const from = this.from();
    const end = this.shownEnd();
    return monthGrid(year, month).map((week) =>
      week.map((iso, column) => {
        const inside = end !== null && iso >= from && iso <= end;
        return {
          iso,
          day: parts(iso)[2],
          label: `${WEEKDAYS[column]} ${formatIsoDate(iso)}${iso === this.today ? ', today' : ''}`,
          out: parts(iso)[1] !== month,
          today: iso === this.today,
          disabled: iso > this.today,
          start: iso === from,
          end: iso === end,
          mid: inside && iso !== from && iso !== end,
          selected: inside,
        };
      }),
    );
  });

  protected readonly status = computed(() => {
    const from = this.from();
    const to = this.to();
    if (from === '') return { text: 'Pick the first day.', error: false, ok: false };
    if (to === null) return { text: 'Now pick the last day.', error: false, ok: false };
    const problem = rangeProblem(from, to, this.today);
    const n = daysIn(from, to);
    if (problem === 'too_long') {
      const months = Math.round(n / 30.44);
      return {
        text: `Pick 1 year or less. This range is about ${months} months.`,
        error: true,
        ok: false,
      };
    }
    if (problem !== null) return { text: 'Pick days up to today.', error: true, ok: false };
    const first = this.data.first;
    const before = first !== null && from < first;
    const text = before
      ? `${n} days. No statements before ${formatIsoDate(first)}, so those days add nothing.`
      : `${n} days.`;
    return { text, error: false, ok: true };
  });

  private readonly injector = inject(Injector);

  // Months since year 0 of the month of this day, moved by `by` months.
  private monthIndex(iso: string, by: number): number {
    const [y, m] = parts(iso);
    return y * 12 + m - 1 + by;
  }

  constructor() {
    afterNextRender(() => {
      const target =
        this.host.nativeElement.querySelector<HTMLElement>('.presets button[tabindex="0"]') ??
        this.host.nativeElement.querySelector<HTMLElement>('[data-end="from"]');
      target?.focus();
    });
  }

  protected span(q: QuickRange): string {
    const year = ` ${parts(this.today)[0]}`;
    return rangeLabel(q.from, q.to, this.today).replace(year, '');
  }

  protected tabStop(q: QuickRange, index: number): number {
    const checked = this.checked();
    return (checked === null ? index === 0 : q.id === checked) ? 0 : -1;
  }

  protected chooseAll() {
    this.ref.close({ from: '', to: '' });
  }

  protected choose(q: QuickRange) {
    this.ref.close({ from: q.from, to: q.to });
  }

  protected presetKey(e: KeyboardEvent) {
    const step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key];
    if (step === undefined) return;
    const buttons = [...this.host.nativeElement.querySelectorAll<HTMLElement>('.presets button')];
    const at = buttons.indexOf(e.target as HTMLElement);
    if (at < 0) return;
    e.preventDefault();
    buttons[(at + step + buttons.length) % buttons.length].focus();
  }

  protected pick(iso: string) {
    if (this.editing() === 'from') {
      this.from.set(iso);
      const to = this.to();
      if (to !== null && to < iso) this.to.set(null);
      this.editing.set('to');
    } else if (iso < this.from()) {
      this.from.set(iso);
    } else {
      this.to.set(iso);
      this.editing.set('from');
    }
    this.focused.set(iso);
    this.hover.set(null);
  }

  protected edit(end: 'from' | 'to') {
    this.editing.set(end);
    this.showDay((end === 'to' ? this.to() : null) ?? (this.from() || this.today), true);
  }

  protected hovered(iso: string | null) {
    if (this.editing() === 'to' && this.hover() !== iso) this.hover.set(iso);
  }

  protected toggleMonths() {
    this.year.set(this.view().year);
    this.choosingMonth.update((on) => !on);
  }

  protected chooseMonth(month: number) {
    this.showDay(toIso(this.year(), month, 1), true);
    this.choosingMonth.set(false);
  }

  protected goBack() {
    if (this.choosingMonth()) this.year.update((y) => y - 1);
    else this.goMonth(-1);
  }

  protected goForward() {
    if (this.choosingMonth()) this.year.update((y) => y + 1);
    else this.goMonth(1);
  }

  protected goMonth(k: -1 | 1) {
    const { year, month } = this.view();
    const next = new Date(Date.UTC(year, month - 1 + k, 1));
    this.view.set({ year: next.getUTCFullYear(), month: next.getUTCMonth() + 1 });
    const first = toIso(next.getUTCFullYear(), next.getUTCMonth() + 1, 1);
    this.focused.set(first > this.today ? this.today : first);
  }

  protected dayKey(e: KeyboardEvent) {
    const button = (e.target as HTMLElement).closest<HTMLElement>('[data-d]');
    if (!button) return;
    const iso = button.dataset['d']!;
    const [y, m, d] = parts(iso);
    const weekday = new Date(Date.UTC(y, m - 1, d)).getUTCDay();
    const moves: Record<string, string | undefined> = {
      ArrowLeft: addDays(iso, -1),
      ArrowRight: addDays(iso, 1),
      ArrowUp: addDays(iso, -7),
      ArrowDown: addDays(iso, 7),
      Home: addDays(iso, -weekday),
      End: addDays(iso, 6 - weekday),
      PageUp: this.sameDayInMonth(y, m - 1, d),
      PageDown: this.sameDayInMonth(y, m + 1, d),
    };
    const target = moves[e.key];
    if (target === undefined) return;
    e.preventDefault();
    this.showDay(target, true);
  }

  // The same day of another month, or its last day when that month is shorter.
  private sameDayInMonth(y: number, m: number, d: number): string {
    const last = new Date(Date.UTC(y, m, 0)).getUTCDate();
    const t = new Date(Date.UTC(y, m - 1, Math.min(d, last)));
    return toIso(t.getUTCFullYear(), t.getUTCMonth() + 1, t.getUTCDate());
  }

  private showDay(iso: string, focus: boolean) {
    const day = iso > this.today ? this.today : iso;
    this.focused.set(day);
    const [y, m] = parts(day);
    if (y !== this.view().year || m !== this.view().month) this.view.set({ year: y, month: m });
    if (!focus) return;
    afterNextRender(
      () => this.host.nativeElement.querySelector<HTMLElement>(`[data-d="${day}"]`)?.focus(),
      { injector: this.injector },
    );
  }

  protected apply(e: Event) {
    e.preventDefault();
    const to = this.to();
    if (to === null || !this.status().ok) return;
    this.ref.close({ from: this.from(), to });
  }

  protected cancel() {
    this.ref.close();
  }

  protected formatted(iso: string | null): string {
    return iso === null || iso === '' ? 'Pick a day' : formatIsoDate(iso);
  }
}
