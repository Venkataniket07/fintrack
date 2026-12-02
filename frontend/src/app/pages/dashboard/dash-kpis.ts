import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  DestroyRef,
  afterNextRender,
  afterRenderEffect,
  computed,
  inject,
  input,
  model,
  signal,
} from '@angular/core';
import { ReportSummary } from '../../models/report';
import { formatInr } from '../../shared/inr';
import { whole } from './dash-money';
import { deltaOf, share, splitOf } from './dash-math';

export type Kind = 'spend' | 'income' | 'invest';

interface Tab {
  id: Kind;
  name: string;
  paise: number;
  goodUp: boolean;
}

const MINUS = '−';

// The three figures of the range, each a tab that chooses what the cards below show, and a bar for where the income
// went. The change under a figure is from the period before; colour says good or bad, and the words say the rest.
@Component({
  selector: 'app-dash-kpis',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '(window:resize)': 'measure()' },
  styleUrl: './dash-kpis.scss',
  templateUrl: './dash-kpis.html',
})
export class DashKpis {
  readonly summary = input.required<ReportSummary>();
  readonly previous = input<ReportSummary | null>(null);
  // How the period before reads in a sentence: "Sep", "1–4 Oct".
  readonly previousLabel = input('');
  readonly kind = model<Kind>('spend');

  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly destroyRef = inject(DestroyRef);
  protected readonly inkX = signal(0);
  protected readonly inkW = signal(0);
  protected readonly inkY = signal(0);

  protected readonly tabs = computed<Tab[]>(() => {
    const s = this.summary();
    return [
      { id: 'spend', name: 'Spends', paise: s.expense.total_paise, goodUp: false },
      { id: 'income', name: 'Income', paise: s.income.total_paise, goodUp: true },
      { id: 'invest', name: 'Invested', paise: s.investment.invested.total_paise, goodUp: true },
    ];
  });

  private readonly earlier = computed(() => {
    const p = this.previous();
    return p
      ? {
          spend: p.expense.total_paise,
          income: p.income.total_paise,
          invest: p.investment.invested.total_paise,
        }
      : null;
  });

  protected readonly changes = computed(() => {
    const before = this.earlier();
    return this.tabs().map((t) => {
      if (!before) return null;
      const d = deltaOf(t.goodUp, t.paise, before[t.id]);
      const amount = `${d.sign}${formatInr(d.paise)}`;
      // The arrow is the direction of the change; the colour is whether that is good.
      const arrow = d.sign === '+' ? '▲' : '▼';
      return { tone: d.tone, arrow, amount, label: this.previousLabel() };
    });
  });

  protected readonly split = computed(() => {
    const s = this.summary();
    return splitOf(s.income.total_paise, s.expense.total_paise, s.investment.invested.total_paise);
  });

  protected readonly splitTitle = computed(() => {
    const sp = this.split();
    if (!sp) return 'Where your income went';
    const last = sp.parts[2].paise;
    return sp.over
      ? `Spends and investments were ${formatInr(last)} more than income`
      : `Where your income of ${formatInr(this.summary().income.total_paise)} went`;
  });

  protected readonly splitParts = computed(() => {
    const sp = this.split();
    if (!sp) return [];
    const colours = [
      'var(--ft-kind-spend)',
      'var(--ft-kind-invest)',
      sp.over ? 'var(--ft-expense)' : 'var(--ft-control)',
    ];
    return sp.parts.map((p, i) => ({
      ...p,
      colour: colours[i],
      money: whole(p.paise),
      share: share(p.paise, sp.base),
    }));
  });

  protected readonly splitLabel = computed(() =>
    this.splitParts()
      .map((p) => `${p.name} ${p.money}`)
      .join(', '),
  );

  protected readonly money = whole;
  protected readonly minus = MINUS;

  constructor() {
    // The underline slides to the chosen tab, so it is placed from where that tab is on screen.
    afterRenderEffect(() => {
      this.kind();
      this.tabs();
      this.measure();
    });
    // The layout settles after the first draw (fonts, a phone's grid), so it is placed again when the width changes.
    afterNextRender(() => {
      if (typeof ResizeObserver === 'undefined') return;
      const watch = new ResizeObserver(() => this.measure());
      watch.observe(this.host.nativeElement);
      this.destroyRef.onDestroy(() => watch.disconnect());
    });
  }

  protected measure() {
    const tab = this.host.nativeElement.querySelector<HTMLElement>(
      '[role="tab"][aria-selected="true"]',
    );
    if (!tab || tab.offsetWidth === 0) return;
    const style = getComputedStyle(tab);
    const left = parseFloat(style.paddingLeft) || 0;
    const right = parseFloat(style.paddingRight) || 0;
    this.inkX.set(tab.offsetLeft + left);
    this.inkW.set(tab.offsetWidth - left - right);
    this.inkY.set(tab.offsetTop + tab.offsetHeight - 2);
  }

  protected choose(id: Kind, focus = false) {
    this.kind.set(id);
    if (focus) {
      queueMicrotask(() =>
        this.host.nativeElement
          .querySelector<HTMLElement>(`[role="tab"][data-kind="${id}"]`)
          ?.focus(),
      );
    }
  }

  protected keydown(e: KeyboardEvent) {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
    const ids = this.tabs().map((t) => t.id);
    const at = ids.indexOf((e.target as HTMLElement).getAttribute('data-kind') as Kind);
    if (at < 0) return;
    e.preventDefault();
    this.choose(ids[(at + (e.key === 'ArrowRight' ? 1 : ids.length - 1)) % ids.length], true);
  }
}
