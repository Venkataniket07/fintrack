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
import { Cadence, OccurrenceState, Series } from '../../models/recurring';
import { RecurringService } from '../../recurring.service';
import { Badge, BadgeTone } from '../../shared/badge';
import { IsoDatePipe, formatIsoDate } from '../../shared/date';
import { EmptyState } from '../../shared/empty-state';
import { Icon, IconName } from '../../shared/icon';
import { InfoButton } from '../../shared/info';
import { formatInr } from '../../shared/inr';
import { Money } from '../../shared/money';
import { ScoreFill } from '../../shared/score-fill';
import { todayIso } from '../../shared/period';
import { ResultService } from '../../shared/result-dialog';
import { Snackbar } from '../../shared/snackbar';
import { MonthItem, Tally, monthFigures, monthItems, monthName } from './month-timeline';
import { ImportLauncher } from '../../shared/open-import';
import { LoadFailure } from '../../shared/load-failure';

// What the chips keep: everything, money out (apart from investments), money in, investments (a SIP: rows in an
// investment category), or only the payments that wait for an answer.
type View = 'all' | 'spend' | 'income' | 'invest' | 'review';

const WORD: Record<OccurrenceState, string> = {
  paid: 'Paid',
  due: 'Due',
  missed: 'Missed',
  no_statement: 'No statement',
  upcoming: 'Upcoming',
};

// The mark before a date: a tick, a cross or a question mark; a payment still to come has a dot, drawn in the page.
const MARK: Record<OccurrenceState, IconName | null> = {
  paid: 'check',
  missed: 'close',
  no_statement: 'help',
  due: null,
  upcoming: null,
};

const CADENCE: Record<Cadence, string> = {
  weekly: 'Every week',
  monthly: 'Monthly',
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
  imports: [LoadFailure, Badge, EmptyState, Icon, InfoButton, IsoDatePipe, Money, ScoreFill],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './recurring.scss',
  templateUrl: './recurring.html',
})
export class Recurring implements OnInit {
  protected readonly svc = inject(RecurringService);
  protected readonly importer = inject(ImportLauncher);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly injector = inject(Injector);
  private readonly bar = inject(Snackbar);
  private readonly results = inject(ResultService);

  private readonly today = todayIso();
  protected readonly monthLabel = monthName(this.today);
  protected readonly todayShort = formatIsoDate(this.today).slice(0, 6);
  protected readonly todayLong = `${Number(this.today.slice(8, 10))} ${this.monthLabel}`;
  protected readonly view = signal<View>('all');
  protected readonly finding = signal(false);
  protected readonly busyId = signal<number | null>(null);
  protected readonly problem = signal<{ id: number; message: string } | null>(null);

  protected readonly confirmed = computed(() => this.svc.items().filter((s) => s.status === 'confirmed'));
  protected readonly suggested = computed(() => this.svc.items().filter((s) => s.status === 'suggested'));
  protected readonly dismissed = computed(() => this.svc.items().filter((s) => s.status === 'dismissed'));
  protected readonly chips = computed<{ view: View; label: string; count: number; badge: boolean }[]>(() => {
    const own = this.confirmed();
    return [
      { view: 'all', label: 'All', count: own.length, badge: false },
      { view: 'spend', label: 'Spends', count: own.filter((s) => this.on('spend', s)).length, badge: false },
      { view: 'income', label: 'Income', count: own.filter((s) => this.on('income', s)).length, badge: false },
      { view: 'invest', label: 'Investments', count: own.filter((s) => this.on('invest', s)).length, badge: false },
      { view: 'review', label: 'Review', count: this.suggested().length, badge: true },
    ];
  });
  // Whether a payment is on the side of the money a chip names.
  private on(view: View, s: { direction: 'debit' | 'credit'; invest: boolean }): boolean {
    if (view === 'invest') return s.invest;
    if (view === 'spend') return s.direction === 'debit' && !s.invest;
    return view === 'income' ? s.direction === 'credit' : true;
  }
  // The chips narrow the dates and the list of payments by the side of the money; Review keeps only the questions.
  protected readonly keeps = (s: { direction: 'debit' | 'credit'; invest: boolean }) => this.on(this.view(), s);
  protected readonly showPayments = computed(() => this.view() !== 'review');
  protected readonly allMonth = computed(() => monthItems(this.svc.items(), this.today));
  protected readonly month = computed(() => this.allMonth().filter(this.keeps));
  protected readonly figures = computed(() => monthFigures(this.allMonth()));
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
  protected readonly payments = computed(() => this.confirmed().filter(this.keeps));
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

  ngOnInit() {
    this.svc.load();
  }

  protected pick(view: View) {
    this.view.set(view);
    this.problem.set(null);
  }

  // Look for new suggestions among the rows imported so far. The detector never confirms.
  protected find() {
    if (this.finding()) return;
    this.finding.set(true);
    this.problem.set(null);
    this.svc.find().subscribe({
      next: (r) => {
        this.finding.set(false);
        const n = r.added;
        this.results.show(
          n === 0
            ? { found: false, title: 'No new repeats found', body: 'Every payment that repeats is already listed, confirmed or turned down.' }
            : {
                found: true,
                title: `Found ${n} ${n === 1 ? 'payment' : 'payments'} that may repeat`,
                body: 'They are under Review. Nothing is added until you say yes.',
              },
        );
        if (n > 0) this.view.set('review');
      },
      error: (e: HttpErrorResponse) => {
        this.finding.set(false);
        this.problem.set({ id: 0, message: importFailure(e).message });
      },
    });
  }

  protected word(i: MonthItem): string {
    return i.state === 'paid' && i.direction === 'credit' ? 'Received' : WORD[i.state];
  }

  protected tone(i: MonthItem): BadgeTone {
    return i.state === 'missed' ? 'expense' : i.state === 'paid' ? 'income' : i.state === 'due' ? 'accent' : 'neutral';
  }

  protected mark(i: MonthItem): IconName | null {
    return MARK[i.state];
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

  // "Monthly, 5th", "Every 3 months, 18th", "Every week": how often, and the day when it is always the same.
  protected schedule(s: Series): string {
    const every = CADENCE[s.cadence];
    if (s.cadence === 'weekly') return every;
    return s.due_day === null ? `${every}, the day varies` : `${every}, ${ordinal(s.due_day)}`;
  }

  // What was seen: the amount, how many payments, and where.
  protected seen(s: Series): string {
    const n = s.occurrences;
    return `${n} ${n === 1 ? 'payment' : 'payments'} · ${s.account_name}`;
  }

  // The next date, or nothing for a series that has no payments left; without a fixed day it is only a guess.
  protected next(s: Series): string | null {
    if (!s.next_due) return null;
    const day = formatIsoDate(s.next_due).slice(0, 6);
    return this.estimated(s) ? `next about ${day}` : `next ${day}`;
  }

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
    this.act(s, this.svc.confirm(s.id), s.status === 'dismissed' ? 'Confirmed.' : 'Confirmed. New payments that fit join it.', 'payments');
  }

  protected dismiss(s: Series) {
    this.act(
      s,
      this.svc.dismiss(s.id),
      'Not recurring. It will not be suggested again. You can bring it back from Turned down.',
      s.status === 'confirmed' ? 'payments' : 'review',
    );
  }

  // Names the series, so a screen reader hears which of many buttons it is on.
  protected label(verb: string, s: Series): string {
    return `${verb}: ${CADENCE[s.cadence].toLowerCase()} payment ${s.direction === 'debit' ? 'to' : 'from'} ${s.party_name}`;
  }

  private act(s: Series, call: Observable<unknown>, message: string, focus: 'review' | 'payments') {
    if (this.busyId() !== null) return;
    this.busyId.set(s.id);
    this.problem.set(null);
    call.subscribe({
      next: () => {
        this.busyId.set(null);
        this.bar.show(message);
        this.refocus(focus);
      },
      error: (e: HttpErrorResponse) => {
        this.busyId.set(null);
        const failure = importFailure(e);
        this.problem.set({ id: s.id, message: failure.message });
        if (STALE.includes(failure.code)) this.svc.load(true);
      },
    });
  }

  // The button that was pressed is gone with its row, so the heading of the card it was in takes the focus.
  private refocus(heading: 'review' | 'payments') {
    afterNextRender(
      () => this.host.nativeElement.querySelector<HTMLElement>(`[data-heading="${heading}"]`)?.focus(),
      { injector: this.injector },
    );
  }
}

// 1st, 2nd, 3rd, 4th, 11th, 21st, 31st.
function ordinal(n: number): string {
  const tail = n % 100 >= 11 && n % 100 <= 13 ? 'th' : (['th', 'st', 'nd', 'rd'][n % 10] ?? 'th');
  return `${n}${tail}`;
}
