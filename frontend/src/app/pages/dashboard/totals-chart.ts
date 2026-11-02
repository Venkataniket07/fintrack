import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { formatInr } from '../../shared/inr';

interface Bar {
  id: 'income' | 'investment' | 'expense';
  label: string;
  paise: number;
  text: string;
  path: string;
  y: number;
  valueX: number;
}

// Geometry in viewBox units. The chart scales down on a narrow screen.
const WIDTH = 420;
const LABELS = 80; // category names, left
const VALUES = 120; // room for the amount after the longest bar
const BAR_MAX = WIDTH - LABELS - VALUES;
const ROW = 48;
const THICK = 20; // a bar is never thicker than 24
const ROUND = 4; // the data end is rounded, the baseline end is square

// A bar that starts square on the baseline and ends with a 4 px rounded corner pair.
function barPath(x: number, y: number, length: number): string {
  if (length < ROUND * 2) return `M${x} ${y}h${length}v${THICK}h${-length}z`;
  const straight = length - ROUND;
  return `M${x} ${y}h${straight}a${ROUND} ${ROUND} 0 0 1 ${ROUND} ${ROUND}v${THICK - ROUND * 2}a${ROUND} ${ROUND} 0 0 1 ${-ROUND} ${ROUND}h${-straight}z`;
}

// Income, money put into investments and expense as three bars from one zero line. Each bar is labelled
// with its name and amount, so colour is never the only signal; the page pairs the chart with a table.
@Component({
  selector: 'app-totals-chart',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styles: `
    :host {
      display: block;
    }
    svg {
      display: block;
      width: 100%;
      max-width: 420px;
      height: auto;
    }
    .baseline {
      stroke: var(--ft-border);
      stroke-width: 1;
    }
    .name {
      fill: var(--ft-text);
      font-size: var(--ft-fs-body);
    }
    .value {
      fill: var(--ft-text);
      font-size: var(--ft-fs-body);
    }
    .income {
      fill: var(--ft-income);
    }
    .investment {
      fill: var(--ft-transfer);
    }
    .expense {
      fill: var(--ft-expense);
    }
  `,
  template: `
    <svg
      [attr.viewBox]="'0 0 ' + width + ' ' + height()"
      role="img"
      aria-labelledby="totals-title totals-desc"
    >
      <title id="totals-title">Income, investment and expense for the period</title>
      <desc id="totals-desc">{{ description() }}</desc>
      <line class="baseline" [attr.x1]="labels" [attr.y1]="0" [attr.x2]="labels" [attr.y2]="height()" />
      @for (b of bars(); track b.id) {
        <text class="name" x="0" [attr.y]="b.y + 15">{{ b.label }}</text>
        @if (b.path) {
          <path [class]="b.id" [attr.d]="b.path"><title>{{ b.label }}: {{ b.text }}</title></path>
        }
        <text class="value ft-amount" [attr.x]="b.valueX" [attr.y]="b.y + 15">{{ b.text }}</text>
      }
    </svg>
  `,
})
export class TotalsChart {
  readonly income = input.required<number>();
  readonly invested = input.required<number>();
  readonly expense = input.required<number>();

  protected readonly width = WIDTH;
  protected readonly labels = LABELS;
  protected readonly height = computed(() => ROW * 3);

  protected readonly bars = computed<Bar[]>(() => {
    const rows = [
      { id: 'income', label: 'Income', paise: this.income() },
      { id: 'investment', label: 'Invested', paise: this.invested() },
      { id: 'expense', label: 'Expense', paise: this.expense() },
    ] as const;
    const top = Math.max(...rows.map((r) => r.paise));
    return rows.map((r, i) => {
      // Geometry only: a pixel length from a ratio. The amount shown is formatted from integer paise.
      const length = top > 0 ? Math.round((r.paise / top) * BAR_MAX) : 0;
      const y = i * ROW + (ROW - THICK) / 2;
      return {
        ...r,
        text: formatInr(r.paise),
        path: length > 0 ? barPath(LABELS, y, length) : '',
        y,
        valueX: LABELS + length + 8,
      };
    });
  });

  protected readonly description = computed(() =>
    this.bars()
      .map((b) => `${b.label} ${b.text}`)
      .join('; '),
  );
}
