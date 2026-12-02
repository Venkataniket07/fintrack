import { ChangeDetectionStrategy, Component, computed, input, output, signal } from '@angular/core';
import { ReportLine, ReportSummary } from '../../models/report';
import { Badge } from '../../shared/badge';
import { formatInr } from '../../shared/inr';
import { whole } from './dash-money';
import { RING_PARTS, RingPart, ringParts, share, waitingSplit } from './dash-math';
import { Kind } from './dash-kpis';

export interface OpenLine {
  kind: Kind;
  line: ReportLine; // for Invested, `key` is the payee's id and `label` its name
}

interface Row extends RingPart {
  colour: string;
  share: string;
  group: boolean;
  untagged: boolean;
  waiting: boolean; // the suggested transfers that wait for a decision, as a part of their own
}

const NAMES: Record<Kind, { title: string; word: string; head: string }> = {
  spend: { title: 'Spends by category', word: 'spends', head: 'Category' },
  income: { title: 'Income by source', word: 'income', head: 'Category' },
  invest: { title: 'Invested by payee', word: 'invested', head: 'Payee' },
};

// The base of each figure's ring; the parts step down in strength from it.
const BASE: Record<Kind, string> = {
  spend: 'var(--ft-kind-spend)',
  income: 'var(--ft-kind-income)',
  invest: 'var(--ft-kind-invest)',
};
const STEPS = [1, 0.74, 0.54, 0.38, 0.26];
const OTHER = 'var(--ft-other)';
const WAITING = 'var(--ft-warn)';
const RADIUS = 86;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;
const SEAM = 3;

// The category (or source, or payee) breakdown of the chosen figure: a ring of five parts and the rest as Other, which
// opens in the table to list them in its place, and a table with the same numbers, and the suggested transfers that wait as a part
// of their own in amber. A name opens the rows behind it; the waiting part opens the Transfers page, where they are
// decided.
@Component({
  selector: 'app-dash-categories',
  imports: [Badge],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './dash-categories.scss',
  templateUrl: './dash-categories.html',
})
export class DashCategories {
  readonly summary = input.required<ReportSummary>();
  readonly kind = input.required<Kind>();
  readonly rangeLabel = input('');
  readonly open = output<OpenLine>();
  readonly openWaiting = output<void>();

  // Other is open: the lines it stands for are listed in its place.
  protected readonly expanded = signal(false);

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

  protected readonly total = computed(() => this.lines().reduce((t, l) => t + l.amount_paise, 0));
  protected readonly count = computed(() => this.lines().reduce((t, l) => t + l.count, 0));

  // The lines less the suggested transfers that wait, which are drawn and listed apart. Money put into investments is
  // by payee, so none of it waits.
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
          label: 'Possible transfer',
          count: w.count,
          amount_paise: w.amount_paise,
          pending_count: 0,
          pending_paise: 0,
        }
      : null;
  });
  private readonly parts = computed(() =>
    ringParts(this.split().lines, this.waiting() ? RING_PARTS - 1 : RING_PARTS),
  );
  // What the ring draws: the parts, then the one that waits.
  private readonly drawn = computed(() => [
    ...this.parts(),
    ...(this.waiting() ? [this.waiting()!] : []),
  ]);

  // The ring's parts with their colours; a part's share is of the whole figure.
  protected readonly ring = computed(() => {
    const total = this.total();
    const parts = this.drawn();
    const seam = parts.length > 1 ? SEAM : 0;
    let offset = 0;
    return parts.map((p, i) => {
      const len = total > 0 ? (p.amount_paise / total) * CIRCUMFERENCE : 0;
      const arc = {
        label: p.label,
        money: whole(p.amount_paise),
        colour: p === this.waiting() ? WAITING : this.colour(p, i),
        dash: `${Math.max(0, len - seam).toFixed(2)} ${CIRCUMFERENCE.toFixed(2)}`,
        offset: (-offset).toFixed(2),
      };
      offset += len;
      return arc;
    });
  });

  private colour(p: RingPart, i: number): string {
    return p.group
      ? OTHER
      : `color-mix(in srgb, ${BASE[this.kind()]} ${STEPS[i] * 100}%, var(--ft-card))`;
  }

  protected readonly rows = computed<Row[]>(() => {
    const total = this.total();
    const out: Row[] = [];
    this.parts().forEach((p, i) => {
      const colour = this.colour(p, i);
      const make = (l: RingPart, group: boolean): Row => ({
        ...l,
        colour,
        group,
        untagged: !group && l.key === null && this.kind() === 'spend',
        waiting: false,
        share: share(l.amount_paise, total),
      });
      if (p.group && this.expanded()) out.push(...(p.members ?? []).map((m) => make(m, false)));
      else out.push(make(p, !!p.group));
    });
    const w = this.waiting();
    if (w) {
      out.push({
        ...w,
        colour: WAITING,
        group: false,
        untagged: false,
        waiting: true,
        share: share(w.amount_paise, total),
      });
    }
    return out;
  });

  // Other is open, so the table ends with the way to group the small ones again.
  protected readonly folded = computed(() => this.expanded() && this.parts().some((p) => p.group));

  protected readonly money = formatInr;
  protected readonly whole = whole;
  protected readonly ringLabel = computed(
    () =>
      `${this.names().title}: ` +
      this.drawn()
        .map((p) => `${p.label} ${formatInr(p.amount_paise)}`)
        .join(', '),
  );

  protected toggleOther() {
    this.expanded.update((v) => !v);
  }

  protected go(line: ReportLine) {
    this.open.emit({ kind: this.kind(), line });
  }
}
