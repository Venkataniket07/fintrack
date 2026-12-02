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
import { LoadState } from '../../load-state';
import { MonthTotals } from '../../models/report';
import { formatInr } from '../../shared/inr';
import { whole } from './dash-money';
import { TrendMonth, trendMonths } from './dash-math';
import { Kind } from './dash-kpis';
import { LoadFailure } from '../../shared/load-failure';

const TITLES: Record<Kind, { title: string; name: string; verb: string; hue: string }> = {
  spend: { title: 'Spends by month', name: 'Spends', verb: 'were', hue: 'var(--ft-kind-spend)' },
  income: { title: 'Income by month', name: 'Income', verb: 'was', hue: 'var(--ft-kind-income)' },
  invest: {
    title: 'Invested by month',
    name: 'Investments',
    verb: 'were',
    hue: 'var(--ft-kind-invest)',
  },
};

const HEIGHT = 250;
const PAD_TOP = 8;
const CALLOUT = 44; // room above the tallest column for the chosen month's total
const PAD_BOTTOM = 34;
const PAD_X = 12;
// The accounts of the chosen month step down in strength from the figure's own hue.
const STEPS = [100, 80, 66, 56];

export interface OpenMonth {
  kind: Kind;
  from: string;
  to: string;
}

// The chosen figure by month, as in the history of a passbook: every month a column, the one chosen coloured and
// split by account with its total in a callout, the others grey (those before the range darker, a month the range
// cuts short lighter), a dotted line at the average of the whole months, then a sentence and a table with the same
// numbers. A month is chosen by pressing its column, and its transactions are one link away.
@Component({
  imports: [LoadFailure],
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
  readonly openMonth = output<OpenMonth>();

  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly destroyRef = inject(DestroyRef);
  private readonly width = signal(640);
  private readonly chosen = signal<string | null>(null);

  protected readonly names = computed(() => TITLES[this.kind()]);
  protected readonly months = computed<TrendMonth[]>(() => {
    const s = this.series();
    return s ? trendMonths(s) : [];
  });

  private readonly figure = (m: TrendMonth): number => {
    const k = this.kind();
    return k === 'spend' ? m.spend : k === 'income' ? m.income : m.invested;
  };

  private readonly values = computed(() => this.months().map((m) => this.figure(m)));

  private readonly average = computed<number | null>(() => {
    const vals = this.values();
    const whole = this.months()
      .map((m, i) => (m.part || m.coverage !== 'full' ? null : vals[i]))
      .filter((v): v is number => v !== null);
    return whole.length ? Math.round(whole.reduce((a, b) => a + b, 0) / whole.length) : null;
  });

  // The month on show: the one pressed, else the last of the range that has some of the figure.
  protected readonly selected = computed(() => {
    const ms = this.months();
    const at = ms.findIndex((m) => `${m.y}-${m.m}` === this.chosen());
    if (at >= 0) return at;
    // The last month of the range that has any of the figure, else the last of the range, so the link is not dim.
    const inside = ms.flatMap((m, i) => (m.inRange ? [i] : []));
    const vals = this.values();
    return inside.filter((i) => vals[i] > 0).pop() ?? inside.pop() ?? ms.length - 1;
  });

  protected readonly meta = computed(
    () =>
      'Choose a month' +
      (this.months().some((m) => m.part) ? ' · lighter: part of a month' : '') +
      (this.months().some((m) => m.coverage !== 'full') ? ' · hatched: statements missing' : ''),
  );

  // Months the statements do not cover at all are not data: they are not drawn as ₹0 and are left out of the highest,
  // the lowest and the average. A month covered in part is drawn and flagged, and counts only as a floor.
  protected readonly gaps = computed(() => this.months().some((m) => m.coverage !== 'full'));

  protected readonly summary = computed(() => {
    const ms = this.months();
    const vals = this.values();
    // The highest of the months that have statements; the lowest of those with every day covered, since a month
    // with days missing is low for that reason.
    const best = (ok: (m: TrendMonth) => boolean, pick: (a: number, b: number) => boolean) =>
      vals.reduce((at, v, i) => (ok(ms[i]) && (at < 0 || pick(v, vals[at])) ? i : at), -1);
    const hi = best((m) => m.coverage !== 'none', (a, b) => a > b);
    const lo = best((m) => m.coverage === 'full', (a, b) => a < b);
    const n = this.names();
    const last = ms[ms.length - 1];
    const avg = this.average();
    const when = (i: number) => `${ms[i].label} ${ms[i].y}`;
    if (ms.length === 0) return '';
    if (hi < 0) return 'No statement covers these months, so there is nothing to show.';
    const missing = ms.filter((m) => m.coverage === 'none').length;
    const partial = ms.filter((m) => m.coverage === 'partial').length;
    return (
      `${n.name} ${n.verb} highest in ${when(hi)} (${formatInr(vals[hi])})` +
      (lo >= 0 && lo !== hi ? ` and lowest in ${when(lo)} (${formatInr(vals[lo])}).` : '.') +
      (last.part && last.coverage !== 'none'
        ? ` ${last.part.from}–${last.part.to} ${last.label}: ${formatInr(vals[vals.length - 1])}.`
        : '') +
      (avg !== null ? ` The dotted line is the average of the full months, ${formatInr(avg)}.` : '') +
      (missing ? ` ${missing} ${missing === 1 ? 'month has' : 'months have'} no statement and ${missing === 1 ? 'is' : 'are'} not counted.` : '') +
      (partial ? ` ${partial} ${partial === 1 ? 'month is' : 'months are'} incomplete: its figure is at least what is shown.` : '')
    );
  });

  // What the chosen month's statements cover, when it is not all of it.
  protected readonly coverNote = computed(() => {
    const m = this.months()[this.selected()];
    if (!m || m.coverage === 'full') return '';
    return m.coverage === 'none'
      ? `${m.label} ${m.y}: no statement covers it, so no figure is shown rather than ₹0.`
      : `${m.label} ${m.y}: statements cover ${m.coveredDays} of ${m.days} days, so this figure is incomplete.`;
  });

  // The chosen month's figure by account, those with none of it left out; the same figure as the column.
  private readonly parts = computed(() => {
    const ms = this.months();
    const m = ms[this.selected()];
    if (!m) return [];
    const k = this.kind();
    return m.accounts
      .map((a) => ({
        name: a.name,
        paise: k === 'spend' ? a.spend_paise : k === 'income' ? a.income_paise : a.invested_paise,
      }))
      .filter((a) => a.paise > 0);
  });

  private shade(i: number): string {
    return `color-mix(in srgb, ${this.names().hue} ${STEPS[Math.min(i, STEPS.length - 1)]}%, var(--ft-card))`;
  }

  protected readonly legend = computed(() =>
    this.parts().map((p, i) => ({ name: p.name, fill: this.shade(i) })),
  );

  protected readonly chart = computed(() => {
    const vals = this.values();
    const ms = this.months();
    const w = this.width();
    const avg = this.average();
    const sel = this.selected();
    const n = Math.max(1, ms.length);
    const band = (w - 2 * PAD_X) / n;
    const bw = Math.min(64, band * 0.58);
    const baseY = HEIGHT - PAD_BOTTOM;
    const topY = PAD_TOP + CALLOUT;
    const max = Math.max(1, ...vals, avg ?? 0);
    const y = (v: number) => baseY - (baseY - topY) * (v / max);
    const parts = this.parts();

    const cols = ms.map((m, i) => {
      const cx = PAD_X + band * i + band / 2;
      const on = i === sel;
      let segs: { y: number; height: number; fill: string; name: string }[] = [];
      if (on) {
        const pieces = parts.length ? parts : [{ name: '', paise: vals[i] }];
        let top = baseY;
        segs = pieces.map((p, k) => {
          const h = Math.max(0, (baseY - topY) * (p.paise / max));
          top -= h;
          return { y: top, height: h, fill: this.shade(k), name: p.name };
        });
      }
      return {
        key: `${m.y}-${m.m}`,
        label: m.label,
        aria:
          m.coverage === 'none'
            ? `${m.label} ${m.y}: no statement`
            : `${m.label} ${m.y}: ${formatInr(vals[i])}${m.coverage === 'partial' ? ', incomplete' : ''}`,
        missing: m.coverage === 'none',
        incomplete: m.coverage === 'partial',
        bandX: PAD_X + band * i,
        bandW: band,
        width: bw,
        x: cx - bw / 2,
        cx,
        y: y(vals[i]),
        height: Math.max(0, baseY - y(vals[i])),
        on,
        before: !m.inRange,
        part: !!m.part,
        segs,
      };
    });

    const text = ms[sel]?.coverage === 'none' ? 'No statement' : whole(vals[sel] ?? 0);
    const tipW = text.length * 8.4 + 26;
    const tipH = 28;
    const cx = cols[sel]?.cx ?? 0;
    const tipX = Math.max(PAD_X, Math.min(cx - tipW / 2, w - PAD_X - tipW));
    const tipY = (cols[sel] ? cols[sel].y : baseY) - tipH - 10;
    const px = Math.max(tipX + 14, Math.min(cx, tipX + tipW - 14));
    const tipPath =
      `M${tipX + 6} ${tipY}h${tipW - 12}a6 6 0 0 1 6 6v${tipH - 12}a6 6 0 0 1-6 6H${px + 6}L${px} ${tipY + tipH + 6}` +
      `L${px - 6} ${tipY + tipH}H${tipX + 6}a6 6 0 0 1-6-6v${-(tipH - 12)}a6 6 0 0 1 6-6z`;

    // The average's label sits on the side away from the chosen column, so the two do not meet.
    const avgText = avg === null ? '' : `avg ${whole(avg)}`;
    const pillW = avgText.length * 7.6 + 24;
    const pillX = sel < n / 2 ? w - PAD_X - pillW - 4 : PAD_X + 4;

    // The latest and the highest month are named by their figure above the bar. A label that would meet the
    // callout, the average or another label is left out; the latest wins over the highest.
    const callout = { l: tipX, r: tipX + tipW, t: tipY, b: tipY + tipH + 6 };
    const average =
      avg === null ? null : { l: pillX, r: pillX + pillW, t: y(avg) - 12, b: y(avg) + 12 };
    const high = vals.reduce((best, v, i) => (!cols[i].missing && v > vals[best] ? i : best), 0);
    const boxes: { l: number; r: number; t: number; b: number }[] = [callout];
    if (average) boxes.push(average);
    const labels: { key: string; x: number; y: number; text: string }[] = [];
    for (const i of new Set([cols.length - 1, high])) {
      const col = cols[i];
      if (!col || col.on || col.missing || !(vals[i] > 0)) continue;
      const text = whole(vals[i]);
      const half = (text.length * 7.4 + 4) / 2;
      const x = Math.max(PAD_X + half, Math.min(col.cx, w - PAD_X - half));
      const box = { l: x - half, r: x + half, t: col.y - 20, b: col.y - 4 };
      const meets = boxes.some((o) => box.l < o.r && o.l < box.r && box.t < o.b && o.t < box.b);
      if (meets) continue;
      boxes.push(box);
      labels.push({ key: col.key, x, y: col.y - 7, text });
    }

    return {
      w,
      labels,
      guides: Array.from({ length: n + 1 }, (_, i) => PAD_X + band * i),
      cols,
      baseY,
      labelY: HEIGHT - 10,
      tip: { path: tipPath, x: tipX + tipW / 2, y: tipY + 19, text },
      avgY: avg === null ? null : y(avg),
      pill: avg === null ? null : { x: pillX, w: pillW, text: avgText },
      left: PAD_X,
      right: w - PAD_X,
      label: `${ms.length} months from ${ms[0]?.label} to ${ms[ms.length - 1]?.label}; highest ${formatInr(Math.max(0, ...vals))}`,
    };
  });

  protected readonly view = computed(() => {
    const m = this.months()[this.selected()];
    return m
      ? {
          label: `View ${m.label} ${m.y} transactions`,
          empty: this.figure(m) <= 0 || m.coverage === 'none',
          from: m.from,
          to: m.to,
        }
      : null;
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

  protected choose(key: string, e?: Event) {
    e?.preventDefault();
    this.chosen.set(key);
  }

  protected open() {
    const v = this.view();
    if (v && !v.empty) this.openMonth.emit({ kind: this.kind(), from: v.from, to: v.to });
  }

  protected value(m: TrendMonth, k: 'spend' | 'income' | 'invested'): number {
    return m[k];
  }
}
