import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ReportSummary } from '../../models/report';
import { formatInr } from '../../shared/inr';
import { gapNames } from './dash-dates';
import { whole } from './dash-money';
import { Comparison, coverOf, waitingSplit } from './dash-math';

// The one headline figure of the page, what was spent in the range, with the warning that it is incomplete right under
// it, and a sentence: how it compares with the period before, the largest category, and the suggested transfers still
// counted in it.
@Component({
  selector: 'app-dash-hero',
  imports: [RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './dash-hero.scss',
  template: `
    <p class="eyebrow">
      <i class="dot" aria-hidden="true"></i>Spent in {{ rangeLabel() }}@if (accountName()) { from {{ accountName() }} }
    </p>
    <p class="figure" [attr.data-len]="size()">{{ figure() }}</p>
    @if (warning(); as w) {
      <p class="incomplete" data-test="coverage-warning">
        <span class="mark" aria-hidden="true"></span>
        <span>
          <b>{{ w.head }}</b> {{ w.rest }}
          <button type="button" class="linkish" (click)="seeStatements.emit()">See statements</button>
        </span>
      </p>
    }
    <p class="lede" aria-live="polite">
      @if (change(); as c) {
        {{ c }}.
      }
      @if (note(); as n) {
        {{ n }}.
      }
      @if (largest(); as l) {
        <b>{{ l }}</b> is the largest part.
      }
      @if (pending(); as p) {
        <a routerLink="/transfers" [queryParams]="{ status: 'suggested' }">
          {{ p.count }} suggested {{ p.count === 1 ? 'transfer' : 'transfers' }}
        </a>
        ({{ p.amount }}) {{ p.count === 1 ? 'is' : 'are' }} counted until you decide.
      }
    </p>
  `,
})
export class DashHero {
  readonly summary = input.required<ReportSummary>();
  readonly previous = input<ReportSummary | null>(null);
  // How the range and the period before read in a sentence: "Sep 2026", "1–4 Oct".
  readonly rangeLabel = input('');
  readonly previousLabel = input('');
  readonly accountName = input<string | null>(null);
  readonly comparison = input<Comparison | null>(null);
  readonly seeStatements = output<void>();

  protected readonly figure = computed(() => whole(this.summary().expense.total_paise));

  // A long figure steps down a size on a phone rather than being cut; the steps are in the stylesheet.
  protected readonly size = computed(() => {
    const n = this.figure().length;
    return n >= 18 ? 'xl' : n >= 15 ? 'l' : 'm';
  });

  // Said from the same per-account dates as the statements card, so the two cannot disagree.
  protected readonly warning = computed(() => {
    const s = this.summary();
    const c = coverOf(s);
    if (c.state === 'none') {
      return { head: 'No statement covers this range.', rest: 'A figure of ₹0 here means no data, not no spending.' };
    }
    if (c.state === 'full') return null;
    return {
      head: 'Not complete:',
      rest: `no statement for ${gapNames(s).join(' · ')}. Spends on those days are missing.`,
    };
  });

  protected readonly change = computed(() => {
    const before = this.previous();
    const c = this.comparison();
    if (!before || !c || c.kind === 'unavailable') return '';
    const d = this.summary().expense.total_paise - before.expense.total_paise;
    return d === 0
      ? `The same as ${this.previousLabel()}`
      : `${formatInr(Math.abs(d))} ${d > 0 ? 'more' : 'less'} than ${this.previousLabel()}`;
  });

  // Why a change cannot be read as better or worse, or why there is none.
  protected readonly note = computed(() => {
    const c = this.comparison();
    return c && c.kind !== 'clean' ? c.note : '';
  });

  // The largest named category; spends with no category come last in the lines and are not one.
  protected readonly largest = computed(() => this.summary().expense.lines.find((l) => l.key !== null)?.label ?? '');

  // What the spends hold of suggested transfers: the sum of the lines' own amounts, which is what the category list
  // shows apart, not the links' amount (a link counts once whichever of its legs is in the range).
  protected readonly pending = computed(() => {
    const w = waitingSplit(this.summary().expense.lines).waiting;
    return w.count > 0 ? { count: w.count, amount: formatInr(w.amount_paise) } : null;
  });
}
