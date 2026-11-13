import { Dialog } from '@angular/cdk/dialog';
import { Overlay } from '@angular/cdk/overlay';
import { ChangeDetectionStrategy, Component, computed, inject, input, output } from '@angular/core';
import { Icon } from '../icon';
import { Period } from '../period';
import { quickRanges, rangeLabel, stepRange } from '../range';
import { DateRangePicker, PickerData } from './date-range-picker';

// One range of days, as every list and report uses it: arrows to the range before and after, and a button that
// opens the quick ranges and a calendar. A range is at most a year and never passes today; the button keeps one
// width so the arrows stay where they are whatever the range says. `first` is the day of the oldest statement:
// there is nothing before it to step to. An empty `from` and `to` is "All dates": no arrows, and the picker offers
// to go back to it when `clearable` is set.
@Component({
  selector: 'app-date-range',
  imports: [Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './date-range.scss',
  templateUrl: './date-range.html',
})
export class DateRange {
  readonly from = input.required<string>();
  readonly to = input.required<string>();
  readonly today = input.required<string>();
  readonly first = input<string | null>(null);
  readonly clearable = input(false);
  readonly changed = output<Period>();

  private readonly dialogs = inject(Dialog);
  private readonly overlay = inject(Overlay);

  private readonly all = computed(() => this.from() === '' || this.to() === '');
  protected readonly label = computed(() =>
    this.all() ? 'All dates' : rangeLabel(this.from(), this.to(), this.today()),
  );
  // The range holds today, so it is the period in progress.
  protected readonly current = computed(
    () => !this.all() && this.from() <= this.today() && this.today() <= this.to(),
  );
  protected readonly preset = computed(
    () =>
      quickRanges(this.today()).find((q) => q.from === this.from() && q.to === this.to())?.label ??
      '',
  );
  // Starts with the words on the button, so a voice command that says them finds it.
  protected readonly name = computed(() => `${[this.label(), this.preset()].filter(Boolean).join(' ')}. Change dates`);
  protected readonly earlier = computed(() =>
    this.all() ? null : stepRange(this.from(), this.to(), this.today(), this.first(), -1),
  );
  protected readonly later = computed(() =>
    this.all() ? null : stepRange(this.from(), this.to(), this.today(), this.first(), 1),
  );

  protected step(range: Period | null) {
    if (range) this.changed.emit(range);
  }

  protected open(e: Event) {
    const button = e.currentTarget as HTMLElement;
    const data: PickerData = {
      from: this.from(),
      to: this.to(),
      today: this.today(),
      first: this.first(),
      clearable: this.clearable(),
    };
    // Under 640 px the popup is a bottom sheet; above it, it hangs from the button.
    const phone = window.innerWidth <= 640;
    const ref = this.dialogs.open<Period | undefined>(DateRangePicker, {
      panelClass: phone ? ['ft-dialog', 'ft-sheet'] : ['ft-dialog'],
      backdropClass: 'ft-dialog-backdrop',
      ariaLabel: 'Choose dates',
      autoFocus: false,
      restoreFocus: button,
      data,
      positionStrategy: phone
        ? undefined
        : this.overlay
            .position()
            .flexibleConnectedTo(button)
            .withPositions([
              {
                originX: 'start',
                originY: 'bottom',
                overlayX: 'start',
                overlayY: 'top',
                offsetY: 8,
              },
              {
                originX: 'start',
                originY: 'top',
                overlayX: 'start',
                overlayY: 'bottom',
                offsetY: -8,
              },
            ])
            .withPush(true),
    });
    ref.closed.subscribe((range) => {
      if (range) this.changed.emit(range);
    });
  }
}
