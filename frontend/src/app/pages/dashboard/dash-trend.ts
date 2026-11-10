import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  afterNextRender,
  computed,
  inject,
  input,
  output,
  signal,
} from '@angular/core';
import { LoadState } from '../../accounts.service';
import { MonthTotals } from '../../models/report';
import { formatInr } from '../../shared/inr';
import { TrendMonth, trendMonths } from './dash-math';
import { Kind } from './dash-kpis';

const TITLES: Record<Kind, { title: string; name: string; verb: string }> = {
  spend: { title: 'Spends by month', name: 'Spends', verb: 'were' },
  income: { title: 'Income by month', name: 'Income', verb: 'was' },
  invest: { title: 'Investments by month', name: 'Investments', verb: 'were' },
};

const HEIGHT = 220;
const PAD_TOP = 8;
const PAD_BOTTOM = 26;

// Round tick values from 0 up past the largest, about four steps.
function ticks(max: number, count = 4): number[] {
  const top = max <= 0 ? 1 : max;
  const raw = top / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? 10 * mag;
  let hi = Math.ceil(top / step) * step;
  if (hi <= top) hi += step;
  const out: number[] = [];
  for (let v = 0; v <= hi + step / 2; v += step) out.push(+v.toFixed(10));
  return out;
}

// ₹1.5L, ₹25k, ₹900: the axis keeps short.
function tickText(paise: number): string {
  const v = paise / 100;
  if (v >= 100_000) return `₹${+(v / 100_000).toFixed(1)}L`;
  if (v >= 1000) return `₹${+(v / 1000).toFixed(0)}k`;
  return `₹${v}`;
}

// The chosen figure by month: the months of the range bright, the months before it grey, a month the range cuts
// short lighter, a dashed line at the average of the whole months, then a sentence and a table with the same numbers.
@Component({
  selector: 'app-dash-trend',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[attr.data-kind]': 'kind()' },
  styleUrl: './dash-trend.scss',
  templateUrl: './dash-trend.html',
})
export class DashTrend {
  readonly kind = input.required<Kind>();
  readonly series = input<{ before: MonthTotals[]; within: MonthTotals[] } | null>(null);
  readonly state = input<LoadState>('ready');
  readonly retry = output<void>();

  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly destroyRef = inject(DestroyRef);
  private readonly width = signal(640);

  protected readonly names = computed(() => TITLES[this.kind()]);
  protected readonly months = computed<TrendMonth[]>(() => {
    const s = this.series();
    return s ? trendMonths(s) : [];
  });

  private readonly values = computed(() => {
    const k = this.kind();
    return this.months().map((m) => (k === 'spend' ? m.spend : k === 'income' ? m.income : m.invested));
  });

  private readonly average = computed<number | null>(() => {
    const vals = this.values();
    const whole = this.months()
      .map((m, i) => (m.part ? null : vals[i]))
      .filter((v): v is number => v !== null);
    return whole.length ? Math.round(whole.reduce((a, b) => a + b, 0) / whole.length) : null;
  });

  protected readonly meta = computed(() => {
    const ms = this.months();
    const rangeOnly = ms.every((m) => m.inRange);
    const part = ms.some((m) => m.part);
    return (rangeOnly ? 'Your range' : 'Highlighted: your range · grey: months before') + (part ? ' · lighter: part of a month' : '');
  });

  protected readonly summary = computed(() => {
    const ms = this.months();
    if (ms.length === 0) return '';
    const vals = this.values();
    const at = (pick: (a: number, b: number) => boolean) => vals.reduce((best, v, i) => (pick(v, vals[best]) ? i : best), 0);
    const hi = at((a, b) => a > b);
    const lo = at((a, b) => a < b);
    const n = this.names();
    const last = ms[ms.length - 1];
    const avg = this.average();
    const when = (i: number) => `${ms[i].label} ${ms[i].y}`;
    return (
      `${n.name} ${n.verb} highest in ${when(hi)} (${formatInr(vals[hi])}) and lowest in ${when(lo)} (${formatInr(vals[lo])}).` +
      (last.part ? ` ${last.part.from}–${last.part.to} ${last.label}: ${formatInr(vals[vals.length - 1])}.` : '') +
      (avg !== null ? ` The dashed line is the average of the full months, ${formatInr(avg)}.` : '')
    );
  });

  protected readonly chart = computed(() => {
    const vals = this.values();
    const ms = this.months();
    const w = this.width();
    const avg = this.average();
    const yt = ticks(Math.max(0, ...vals, avg ?? 0));
    const padL = 14 + Math.max(...yt.map((v) => tickText(v * 1).length)) * 7;
    const band = (w - padL) / Math.max(1, ms.length);
    const bw = Math.max(2, band * 0.62);
    const top = yt[yt.length - 1];
    const y = (v: number) => PAD_TOP + (HEIGHT - PAD_TOP - PAD_BOTTOM) * (1 - v / top);
    return {
      w,
      ticks: yt.map((v) => ({ y: y(v), text: tickText(v) })),
      padL,
      bars: ms.map((m, i) => ({
        x: padL + band * i + (band - bw) / 2,
        y: y(vals[i]),
        width: bw,
        height: Math.max(0, y(0) - y(vals[i])),
        cx: padL + band * i + band / 2,
        label: m.label,
        on: m.inRange,
        part: !!m.part,
        tip: `${m.label} ${m.y}: ${formatInr(vals[i])}`,
      })),
      avgY: avg === null ? null : y(avg),
      baseY: HEIGHT - PAD_BOTTOM + 18,
      label: `${ms.length} bars from ${ms[0]?.label} to ${ms[ms.length - 1]?.label}; highest ${formatInr(Math.max(0, ...vals))}`,
    };
  });

  protected readonly height = HEIGHT;
  protected readonly money = formatInr;

  constructor() {
    // The chart is drawn to the width it has; a resize draws it again.
    afterNextRender(() => {
      // The host is always there, whatever the card shows; the chart is as wide as it.
      const box = this.host.nativeElement;
      if (typeof ResizeObserver === 'undefined') return;
      const watch = new ResizeObserver(() => {
        if (box.clientWidth > 0) this.width.set(box.clientWidth);
      });
      watch.observe(box);
      this.destroyRef.onDestroy(() => watch.disconnect());
    });
  }

  protected value(m: TrendMonth, k: 'spend' | 'income' | 'invested'): number {
    return m[k];
  }
}
