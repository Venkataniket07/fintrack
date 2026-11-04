import { ChangeDetectionStrategy, Component, computed, input, output, signal } from '@angular/core';
import { ReportLine, ReportSummary } from '../../models/report';
import { formatInr } from '../../shared/inr';
import { RingPart, ringParts, share } from './dash-math';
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
}

const NAMES: Record<Kind, { title: string; word: string; head: string }> = {
  spend: { title: 'Spends by category', word: 'spends', head: 'Category' },
  income: { title: 'Income by source', word: 'income', head: 'Category' },
  invest: { title: 'Invested by payee', word: 'invested', head: 'Payee' },
};

// The base of each figure's ring; the parts step down in strength from it.
const BASE: Record<Kind, string> = { spend: 'var(--ft-select)', income: '#e6e6e6', invest: '#b4b4b4' };
const STEPS = [1, 0.74, 0.54, 0.38, 0.26];
const OTHER = '#4a4a4a';
const RADIUS = 86;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;
const SEAM = 3;

// The category (or source, or payee) breakdown of the chosen figure: a ring of five parts and the rest as Other, and
// a table with the same numbers. A name opens the rows behind it.
@Component({
  selector: 'app-dash-categories',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './dash-categories.scss',
  templateUrl: './dash-categories.html',
})
export class DashCategories {
  readonly summary = input.required<ReportSummary>();
  readonly kind = input.required<Kind>();
  readonly rangeLabel = input('');
  readonly open = output<OpenLine>();

  // Show the small ones one by one instead of as Other.
  protected readonly all = signal(false);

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
        }));
    }
  });

  protected readonly total = computed(() => this.lines().reduce((t, l) => t + l.amount_paise, 0));
  protected readonly count = computed(() => this.lines().reduce((t, l) => t + l.count, 0));

  private readonly parts = computed(() => ringParts(this.lines()));

  // The ring's parts with their colours; a part's share is of the whole figure.
  protected readonly ring = computed(() => {
    const total = this.total();
    const parts = this.parts();
    const seam = parts.length > 1 ? SEAM : 0;
    let offset = 0;
    return parts.map((p, i) => {
      const len = total > 0 ? (p.amount_paise / total) * CIRCUMFERENCE : 0;
      const arc = {
        label: p.label,
        money: formatInr(p.amount_paise),
        colour: this.colour(p, i),
        dash: `${Math.max(0, len - seam).toFixed(2)} ${CIRCUMFERENCE.toFixed(2)}`,
        offset: (-offset).toFixed(2),
      };
      offset += len;
      return arc;
    });
  });

  private colour(p: RingPart, i: number): string {
    return p.group ? OTHER : `color-mix(in srgb, ${BASE[this.kind()]} ${STEPS[i] * 100}%, #111)`;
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
        share: share(l.amount_paise, total),
      });
      if (p.group && this.all()) out.push(...(p.members ?? []).map((m) => make(m, false)));
      else out.push(make(p, !!p.group));
    });
    return out;
  });

  protected readonly hasOther = computed(() => this.parts().some((p) => p.group));
  protected readonly lineCount = computed(() => this.lines().filter((l) => l.amount_paise > 0).length);

  protected readonly money = formatInr;
  protected readonly ringLabel = computed(
    () =>
      `${this.names().title}: ` +
      this.parts()
        .map((p) => `${p.label} ${formatInr(p.amount_paise)}`)
        .join(', '),
  );

  protected toggleAll() {
    this.all.update((v) => !v);
  }

  protected go(line: ReportLine) {
    this.open.emit({ kind: this.kind(), line });
  }
}
