import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  Injector,
  OnInit,
  afterNextRender,
  computed,
  inject,
  signal,
} from '@angular/core';
import { Observable } from 'rxjs';
import { importFailure } from '../../imports.service';
import { Cadence, OccurrenceState, Series, SeriesStatus } from '../../models/recurring';
import { RecurringService } from '../../recurring.service';
import { Badge, BadgeTone } from '../../shared/badge';
import { IsoDatePipe, formatIsoDate } from '../../shared/date';
import { EmptyState } from '../../shared/empty-state';
import { formatInr } from '../../shared/inr';
import { todayIso } from '../../shared/period';
import { Money } from '../../shared/money';
import { MonthItem, Tally, monthFigures, monthItems, monthName } from './month-timeline';

const TABS: readonly { status: SeriesStatus; label: string }[] = [
  { status: 'suggested', label: 'Suggested' },
  { status: 'confirmed', label: 'Confirmed' },
  { status: 'dismissed', label: 'Dismissed' },
];

const WORD: Record<OccurrenceState, string> = {
  paid: 'Paid',
  due: 'Due',
  missed: 'Missed',
  no_statement: 'No statement',
  upcoming: 'Upcoming',
};

const CADENCE: Record<Cadence, string> = {
  weekly: 'Every week',
  monthly: 'Every month',
  quarterly: 'Every 3 months',
  half_yearly: 'Every 6 months',
  yearly: 'Every year',
};

// A refusal that means the list on screen is out of date: nothing was changed, so show it as it is now.
const STALE = ['unknown_series'];

// Payments that repeat at the same amount: EMIs, SIPs, rent, insurance, subscriptions. The detector only
// suggests; confirming and dismissing are the user's clicks. Nothing here changes a total.
@Component({
  selector: 'app-recurring',
  imports: [Badge, EmptyState, IsoDatePipe, Money],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './recurring.scss',
  templateUrl: './recurring.html',
})
export class Recurring implements OnInit {
  protected readonly svc = inject(RecurringService);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly injector = inject(Injector);

  protected readonly tabs = TABS;
  private readonly today = todayIso();
  protected readonly monthLabel = monthName(this.today);
  protected readonly todayShort = formatIsoDate(this.today).slice(0, 6);
  protected readonly todayLong = `${Number(this.today.slice(8, 10))} ${this.monthLabel}`;
  protected readonly monthView = signal<'timeline' | 'table'>('timeline');
  protected readonly hasConfirmed = computed(() => this.svc.items().some((s) => s.status === 'confirmed'));
  protected readonly month = computed(() => monthItems(this.svc.items(), this.today));
  protected readonly figures = computed(() => monthFigures(this.month()));
  protected readonly stateFigures = computed<{ label: string; tally: Tally }[]>(() => {
    const f = this.figures().byState;
    return [
      { label: 'Paid', tally: f.paid },
      { label: 'Due', tally: f.due },
      { label: 'Missed', tally: f.missed },
      { label: 'Upcoming', tally: f.upcoming },
      { label: 'No statement', tally: f.no_statement },
    ];
  });
  // What has passed, a line for today, then what is still to come; a date of today counts as passed.
  protected readonly timeline = computed(() => {
    const out: { key: string; item: MonthItem | null }[] = [];
    let marked = false;
    for (const i of this.month()) {
      if (!marked && i.date > this.today) {
        out.push({ key: 'today', item: null });
        marked = true;
      }
      out.push({ key: i.seriesId + i.date, item: i });
    }
    if (!marked) out.push({ key: 'today', item: null });
    return out;
  });
  protected readonly shown = signal<SeriesStatus>('suggested');
  protected readonly busyId = signal<number | null>(null);
  protected readonly problem = signal<{ id: number; message: string } | null>(null);
  protected readonly notice = signal(''); // announced after an action
  protected readonly counts = computed(() => {
    const n: Record<SeriesStatus, number> = { suggested: 0, confirmed: 0, dismissed: 0 };
    for (const s of this.svc.items()) n[s.status] += 1;
    return n;
  });
  protected readonly visible = computed(() => this.svc.items().filter((s) => s.status === this.shown()));

  ngOnInit() {
    this.svc.load();
  }

  protected show(status: SeriesStatus) {
    this.shown.set(status);
    this.clearMessages();
  }

  protected tabLabel(t: { status: SeriesStatus; label: string }): string {
    return `${t.label} (${this.counts()[t.status]})`;
  }

  protected word(i: MonthItem): string {
    return i.state === 'paid' && i.direction === 'credit' ? 'Received' : WORD[i.state];
  }

  protected tone(i: MonthItem): BadgeTone {
    return i.state === 'missed' ? 'expense' : i.state === 'paid' ? 'income' : i.state === 'due' ? 'accent' : 'neutral';
  }

  // Missed and No statement say different things: only the first means the statement was there and the payment was not.
  protected detail(i: MonthItem): string {
    const day = formatIsoDate(i.date).slice(0, 6);
    switch (i.state) {
      case 'paid':
        return `${i.direction === 'credit' ? 'Came in' : 'Paid'} ${day} · ${i.account}`;
      case 'missed':
        return `Expected ${day} · ${i.account}’s statements cover this date and it is not there`;
      case 'no_statement':
        return `Expected ${day} · No statement covers this date in ${i.account}`;
      default:
        return `Due ${day} · ${i.account}`;
    }
  }

  protected cadence(s: Series): string {
    return CADENCE[s.cadence];
  }

  // The day of the month it is due, when it is always the same; weekly needs no day. A weekend or bank
  // holiday can move the payment to a later working day.
  protected dueRule(s: Series): string | null {
    if (s.cadence === 'weekly') return null;
    if (s.due_day === null) return 'The day varies';
    if (s.due_day >= 29) return `Day ${s.due_day}, or the last day of a shorter month, or the next working day`;
    return `Day ${s.due_day} of the month, or the next working day`;
  }

  // Without a fixed day the date is the last payment's day, so it is only a guess.
  protected estimated(s: Series): boolean {
    return s.cadence !== 'weekly' && s.due_day === null;
  }

  // A payment is missed only where a statement covers its date; where none does, nothing can be said.
  protected count(s: Series, state: OccurrenceState): number {
    return s.expected.filter((o) => o.state === state).length;
  }

  protected driftText(s: Series): string {
    const d = s.drift_paise ?? 0;
    return `Last paid ${formatInr(Math.abs(d))} ${d > 0 ? 'more' : 'less'} than expected`;
  }

  protected confirm(s: Series) {
    this.act(s, this.svc.confirm(s.id), s.status === 'dismissed' ? 'Confirmed.' : 'Confirmed. New payments that fit join it.');
  }

  protected dismiss(s: Series) {
    this.act(s, this.svc.dismiss(s.id), 'Dismissed. It will not be suggested again. You can confirm it from Dismissed.');
  }

  // Names the series, so a screen reader hears which of many buttons it is on.
  protected label(verb: string, s: Series): string {
    return `${verb} the ${this.cadence(s).toLowerCase()} payment ${s.direction === 'debit' ? 'to' : 'from'} ${s.party_name}`;
  }

  private act(s: Series, call: Observable<unknown>, message: string) {
    if (this.busyId() !== null) return;
    this.busyId.set(s.id);
    this.clearMessages();
    call.subscribe({
      next: () => {
        this.busyId.set(null);
        this.notice.set(message);
        this.refocus();
      },
      error: (e: HttpErrorResponse) => {
        this.busyId.set(null);
        const failure = importFailure(e);
        this.problem.set({ id: s.id, message: failure.message });
        if (STALE.includes(failure.code)) this.svc.load(true);
      },
    });
  }

  private clearMessages() {
    this.notice.set('');
    this.problem.set(null);
  }

  // The button that was pressed is gone with its card, so the list's heading takes the focus.
  private refocus() {
    afterNextRender(() => this.host.nativeElement.querySelector<HTMLElement>('[data-list-heading]')?.focus(), {
      injector: this.injector,
    });
  }
}
