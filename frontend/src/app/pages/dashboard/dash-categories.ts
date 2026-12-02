import { ChangeDetectionStrategy, Component, ElementRef, computed, inject, input, model, output, signal } from '@angular/core';
import { ReportLine, ReportSummary } from '../../models/report';
import { Badge } from '../../shared/badge';
import { categoryColour } from '../../shared/category-colour';
import { Icon } from '../../shared/icon';
import { formatInr } from '../../shared/inr';
import { whole } from './dash-money';
import { RingPart, ringParts, share, waitingSplit } from './dash-math';
import { Kind } from './dash-kpis';

export interface OpenLine {
  kind: Kind;
  line: ReportLine; // for Invested, `key` is the payee's id and `label` its name
}

interface Row extends RingPart {
  colour: string;
  share: string;
  group: boolean;
  child: boolean; // a line that stands behind Other, listed in its place
  untagged: boolean;
  waiting: boolean; // the suggested transfers that wait for a decision, as a part of their own
  width: number; // the line's share of the whole, as a percent: the bars are on a true 0 to 100 scale
}

const NAMES: Record<Kind, { title: string; word: string; head: string }> = {
  spend: { title: 'Spends by category', word: 'spends', head: 'Category' },
  income: { title: 'Income by source', word: 'income', head: 'Category' },
  invest: { title: 'Invested by payee', word: 'invested', head: 'Payee' },
};

const TABS: { id: Kind; name: string }[] = [
  { id: 'spend', name: 'Spends' },
  { id: 'income', name: 'Income' },
  { id: 'invest', name: 'Invested' },
];

// The base of an income or investment line's colour; the lines step down in strength from it. Spends take the colour of
// the family their category belongs to.
const BASE: Record<Kind, string> = {
  spend: 'var(--ft-kind-spend)',
  income: 'var(--ft-kind-income)',
  invest: 'var(--ft-kind-invest)',
};
const STEPS = [1, 0.8, 0.66, 0.56, 0.46, 0.38, 0.3];
const SHOWN = 7;
const FIRST = 5; // the lines a narrow card shows before "Show all"
const OTHER = 'var(--ft-cat-other)';
const WAITING = 'var(--ft-warn)';

// The breakdown of the chosen figure, as ranked bars: the largest seven lines and the rest as Other, which opens in
// place to list them, and the suggested transfers that wait as a line of their own in amber. A name opens the rows
// behind it; the waiting line opens the Transfers page, where they are decided. Spends, Income and Invested are a
// choice made here, and the months below follow it.
@Component({
  selector: 'app-dash-categories',
  imports: [Badge, Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[class.all]': 'all()' },
  styleUrl: './dash-categories.scss',
  templateUrl: './dash-categories.html',
})
export class DashCategories {
  readonly summary = input.required<ReportSummary>();
  readonly kind = model<Kind>('spend');
  readonly rangeLabel = input('');
  readonly open = output<OpenLine>();
  readonly openWaiting = output<void>();

  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);

  // Other is open: the lines it stands for are listed in its place.
  protected readonly expanded = signal(false);
  // On a narrow card only the first lines show until this is pressed.
  protected readonly all = signal(false);
  protected readonly FIRST = FIRST;

  protected readonly tabs = TABS;
  protected readonly names = computed(() => NAMES[this.kind()]);

  private readonly lines = computed<ReportLine[]>(() => {
    const s = this.summary();
    switch (this.kind()) {
      case 'spend':
        return s.expense.lines;
      case 'income':
        return s.income.lines;
      default:
        return s.investment.invested.payees.map((p) => ({
          key: p.party_id === null ? null : String(p.party_id),
          label: p.name ?? 'No payee',
          count: p.count,
          amount_paise: p.amount_paise,
          pending_count: 0,
          pending_paise: 0,
        }));
    }
  });

  // The figure's own total, the one the headline and tiles show; the lines add up to it, so the shares do too.
  protected readonly total = computed(() => {
    const s = this.summary();
    switch (this.kind()) {
      case 'spend':
        return s.expense.total_paise;
      case 'income':
        return s.income.total_paise;
      default:
        return s.investment.invested.total_paise;
    }
  });

  // The lines less the suggested transfers that wait, which are listed apart. Money put into investments is by payee, so
  // none of it waits.
  private readonly split = computed(() =>
    this.kind() === 'invest'
      ? { lines: this.lines(), waiting: { count: 0, amount_paise: 0 } }
      : waitingSplit(this.lines()),
  );
  private readonly waiting = computed<RingPart | null>(() => {
    const w = this.split().waiting;
    return w.amount_paise > 0
      ? {
          key: '@waiting',
          label: 'Suggested transfers',
          count: w.count,
          amount_paise: w.amount_paise,
          pending_count: 0,
          pending_paise: 0,
        }
      : null;
  });
  private readonly parts = computed(() => ringParts(this.split().lines, SHOWN));

  private colour(l: ReportLine, i: number): string {
    return this.kind() === 'spend'
      ? l.key === null
        ? 'transparent'
        : categoryColour(l.key).colour
      : `color-mix(in srgb, ${BASE[this.kind()]} ${STEPS[Math.min(i, STEPS.length - 1)] * 100}%, var(--ft-surface-1))`;
  }

  protected readonly rows = computed<Row[]>(() => {
    const total = this.total();
    const out: Omit<Row, 'width'>[] = [];
    this.parts().forEach((p, i) => {
      const make = (l: RingPart, group: boolean, child: boolean, at: number): Omit<Row, 'width'> => ({
        ...l,
        colour: group ? OTHER : this.colour(l, at),
        group,
        child,
        untagged: !group && l.key === null && this.kind() === 'spend',
        waiting: false,
        share: share(l.amount_paise, total),
      });
      out.push(make(p, !!p.group, false, i));
      if (p.group && this.expanded()) {
        (p.members ?? []).forEach((m, k) => out.push(make(m, false, true, SHOWN + k)));
      }
    });
    const w = this.waiting();
    if (w) {
      out.push({
        ...w,
        colour: WAITING,
        group: false,
        child: false,
        untagged: false,
        waiting: true,
        share: share(w.amount_paise, total),
      });
    }
    return out.map((r) => ({ ...r, width: total > 0 ? Math.max(0.5, (r.amount_paise / total) * 100) : 0 }));
  });

  // Other is open, so the list ends with the way to group the small ones again.
  protected readonly folded = computed(() => this.expanded() && this.parts().some((p) => p.group));

  protected readonly money = whole;
  protected readonly exact = formatInr;

  protected toggleAll() {
    this.all.update((v) => !v);
  }

  protected toggleOther() {
    this.expanded.update((v) => !v);
  }

  protected go(line: ReportLine) {
    this.open.emit({ kind: this.kind(), line });
  }

  // The row's own opening, for a press anywhere on it; a name is a button for the keyboard.
  protected press(r: Row) {
    if (r.group) this.toggleOther();
    else if (r.waiting) this.openWaiting.emit();
    else this.go(r);
  }

  protected choose(id: Kind, focus = false) {
    this.kind.set(id);
    this.expanded.set(false);
    this.all.set(false);
    if (focus) {
      queueMicrotask(() =>
        this.host.nativeElement.querySelector<HTMLElement>(`[role="tab"][data-kind="${id}"]`)?.focus(),
      );
    }
  }

  protected keydown(e: KeyboardEvent) {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
    const ids = TABS.map((t) => t.id);
    const at = ids.indexOf((e.target as HTMLElement).getAttribute('data-kind') as Kind);
    if (at < 0) return;
    e.preventDefault();
    this.choose(ids[(at + (e.key === 'ArrowRight' ? 1 : ids.length - 1)) % ids.length], true);
  }
}
