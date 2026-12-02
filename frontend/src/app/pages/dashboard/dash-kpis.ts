import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { ReportSummary } from '../../models/report';
import { formatInr } from '../../shared/inr';
import { whole } from './dash-money';
import { Comparison, deltaOf, share, splitOf } from './dash-math';

export type Kind = 'spend' | 'income' | 'invest';

interface Tile {
  id: 'income' | 'invest' | 'left';
  name: string;
  paise: number; // what the tile shows
  value: number; // what is compared: the same, but Left over keeps its sign
  goodUp: boolean | null; // null: no good direction (money put in is neither better nor worse for being more)
  before: number | null;
}

// Income, what was put into investments and what was left over, each with its change from the period before, and a bar
// for where the income went. Colour says good or bad where there is a direction, and the words say the rest; when the
// comparison is not like for like the changes are drawn neutral and say why. What was spent is the headline above.
@Component({
  selector: 'app-dash-kpis',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[class.stack]': 'tooLong()' },
  styleUrl: './dash-kpis.scss',
  templateUrl: './dash-kpis.html',
})
export class DashKpis {
  readonly summary = input.required<ReportSummary>();
  readonly previous = input<ReportSummary | null>(null);
  // How the period before reads in a sentence: "Sep", "1–4 Oct".
  readonly previousLabel = input('');
  readonly comparison = input<Comparison | null>(null);

  private static leftOf(s: ReportSummary): number {
    return s.income.total_paise - s.expense.total_paise - s.investment.invested.total_paise;
  }

  protected readonly tiles = computed<Tile[]>(() => {
    const s = this.summary();
    const p = this.previous();
    const left = DashKpis.leftOf(s);
    return [
      {
        id: 'income',
        name: 'Income',
        paise: s.income.total_paise,
        value: s.income.total_paise,
        goodUp: true,
        before: p ? p.income.total_paise : null,
      },
      {
        id: 'invest',
        name: 'Invested',
        paise: s.investment.invested.total_paise,
        value: s.investment.invested.total_paise,
        goodUp: null,
        before: p ? p.investment.invested.total_paise : null,
      },
      {
        id: 'left',
        name: left >= 0 ? 'Left over' : 'Over income',
        paise: Math.abs(left),
        value: left,
        goodUp: true,
        before: p ? DashKpis.leftOf(p) : null,
      },
    ];
  });

  // A figure of 12 characters or more (lakhs with paise) does not fit a third of the card, so each gets a row.
  protected readonly tooLong = computed(() => this.tiles().some((t) => whole(t.paise).length >= 12));

  protected readonly changes = computed(() => {
    const c = this.comparison();
    return this.tiles().map((t) => {
      if (t.before === null || !c || c.kind === 'unavailable') return null;
      const d = deltaOf(t.goodUp, t.value, t.before);
      // The arrow is the direction of the figure on show; the colour is whether that is good, and only a like-for-like
      // comparison of a figure with a good direction has one.
      const sameSide = (t.value >= 0) === (t.before >= 0);
      const up = t.id === 'left' && sameSide ? Math.abs(t.value) > Math.abs(t.before) : d.sign === '+';
      const tone = c.kind === 'qualified' && (d.tone === 'good' || d.tone === 'bad') ? 'neutral' : d.tone;
      return {
        tone,
        arrow: up ? '▲' : '▼',
        amount: `${d.sign}${formatInr(d.paise)}`,
        label: this.previousLabel(),
      };
    });
  });

  protected readonly split = computed(() => {
    const s = this.summary();
    return splitOf(s.income.total_paise, s.expense.total_paise, s.investment.invested.total_paise);
  });

  protected readonly splitTitle = computed(() => {
    const sp = this.split();
    if (!sp) return 'Where your income went';
    if (sp.income <= 0) return `${formatInr(sp.out)} went out with no income to set it against`;
    return sp.over > 0
      ? `Spends and investments were ${formatInr(sp.over)} more than income`
      : `Where your income of ${formatInr(sp.income)} went`;
  });

  // Each part is a share of income. When more went out than came in, the bar is what went out and the income is the
  // line across it: the portion past the line is the excess, not a part of its own.
  protected readonly splitParts = computed(() => {
    const sp = this.split();
    if (!sp) return [];
    const colours = ['var(--ft-kind-spend)', 'var(--ft-kind-invest)', null];
    return sp.parts.map((p, i) => ({
      ...p,
      colour: colours[i],
      hatch: colours[i] === null,
      money: whole(p.paise),
      share: share(p.paise, sp.income),
    }));
  });

  // Where the income line falls along the bar, as a percent, when the bar is longer than the income.
  protected readonly line = computed(() => {
    const sp = this.split();
    return sp && sp.over > 0 && sp.income > 0 ? Math.round((sp.income / sp.out) * 10_000) / 100 : null;
  });

  // "114.4% of income went out", and how far past it.
  protected readonly used = computed(() => {
    const sp = this.split();
    return sp && sp.income > 0 && sp.over > 0 ? { share: share(sp.out, sp.income), over: whole(sp.over) } : null;
  });

  protected readonly splitLabel = computed(() => {
    const sp = this.split();
    const parts = this.splitParts()
      .map((p) => `${p.name} ${p.money}, ${p.share} of income`)
      .join('; ');
    return sp && sp.over > 0 ? `${parts}; ${whole(sp.over)} more than income` : parts;
  });

  protected readonly money = whole;
}
