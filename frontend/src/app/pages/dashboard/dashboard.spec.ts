import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  TestRequest,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { Router, provideRouter } from '@angular/router';
import { vi } from 'vitest';
import { MonthTotals, ReportSummary } from '../../models/report';
import { account } from '../../testing/account-fixture';
import { buttonIn, flat, tick, type as typeInto } from '../../testing/dialog-helpers';
import { group, summary } from '../../testing/report-fixture';
import { category, page, txn } from '../../testing/transaction-fixture';
import { DashTrend } from './dash-trend';
import { Dashboard } from './dashboard';
import { ImportLauncher } from '../../shared/open-import';

const month = (m: string, from: string, to: string, spend: number): MonthTotals => ({
  month: m,
  date_from: from,
  date_to: to,
  spend_paise: spend,
  spend_count: spend ? 1 : 0,
  income_paise: 0,
  income_count: 0,
  invested_paise: 0,
  invested_count: 0,
  accounts: [],
  days: Number(to.slice(8)) - Number(from.slice(8)) + 1,
  covered_days: Number(to.slice(8)) - Number(from.slice(8)) + 1,
  coverage: 'full',
});

describe('Dashboard page', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<Dashboard>;

  beforeEach(async () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date(2026, 9, 26, 12, 0, 0)); // 26 Oct 2026 in this computer's calendar
    await TestBed.configureTestingModule({
      imports: [Dashboard],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(Dashboard);
    fixture.detectChanges();
  });

  afterEach(() => {
    TestBed.inject(Dialog).closeAll();
    http.verify();
    vi.useRealTimers();
  });

  const root = () => fixture.nativeElement as HTMLElement;
  const text = () => root().textContent?.replace(/\s+/g, ' ') ?? '';
  const button = (label: string) =>
    [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === label);

  const summaryAsk = (from: string, to: string): TestRequest =>
    http.expectOne(
      (r) =>
        r.url === '/api/reports/summary' &&
        r.params.get('date_from') === from &&
        r.params.get('date_to') === to,
    );
  const noSummaryAsk = () => http.expectNone((r) => r.url === '/api/reports/summary');
  const monthsAsks = () => http.match((r) => r.url === '/api/reports/monthly');
  const noMonthsAsk = () => http.expectNone((r) => r.url === '/api/reports/monthly');
  const dates = (r: TestRequest) =>
    `${r.request.params.get('date_from')}..${r.request.params.get('date_to')}`;

  // Answers what the page asks for when it opens: the accounts, the totals, the same days of the month before, and the
  // months (this one so far, and the five before it).
  function start(
    now: ReportSummary = summary(),
    before: ReportSummary | null = summary({ date_from: '2026-09-01' }),
  ) {
    http
      .expectOne('/api/accounts')
      .flush([
        account({ id: 1, name: 'Test Savings', bank: 'HDFC', account_no_masked: 'XXXX0001' }),
      ]);
    summaryAsk('2026-10-01', '2026-10-26').flush(now);
    const prev = summaryAsk('2026-09-01', '2026-09-26');
    if (before) prev.flush(before);
    else prev.flush('down', { status: 500, statusText: 'Server Error' });
    const [within, earlier] = monthsAsks();
    within.flush({ months: [month('2026-10', '2026-10-01', '2026-10-26', 150_000)] });
    earlier.flush({ months: [month('2026-09', '2026-09-01', '2026-09-30', 200_000)] });
    fixture.detectChanges();
  }

  describe('states', () => {
    it('asks for this month so far, the same days of the month before, and the months, and says it is loading', () => {
      expect(root().querySelector('[role="status"]')?.textContent).toContain('Loading');
      http.expectOne('/api/accounts').flush([]);
      expect(dates(summaryAsk('2026-10-01', '2026-10-26'))).toBe('2026-10-01..2026-10-26');
      summaryAsk('2026-09-01', '2026-09-26');
      const [within, before] = monthsAsks();
      expect(dates(within)).toBe('2026-10-01..2026-10-26');
      expect(dates(before)).toBe('2026-05-01..2026-09-30');
    });

    it('says what to do when nothing is imported', () => {
      start(summary({ has_imports: false }));
      expect(text()).toContain('Import your first statement');
      const opens = vi.spyOn(TestBed.inject(ImportLauncher), 'open').mockResolvedValue();
      [...root().querySelectorAll('button')]
        .find((b) => b.textContent?.trim() === 'Import a statement')!
        .click();
      expect(opens).toHaveBeenCalled();
      expect(root().querySelector('app-dash-kpis')).toBeNull();
    });

    it('has one Import action when nothing is imported: the header button waits for the first statement', () => {
      start(summary({ has_imports: false }));
      expect(button('Import statement')).toBeUndefined();
      expect(
        [...root().querySelectorAll('button')].filter((b) => b.textContent?.includes('Import')),
      ).toHaveLength(1);
    });

    it('shows a plain error with a working retry', () => {
      http.expectOne('/api/accounts').flush([]);
      summaryAsk('2026-10-01', '2026-10-26').flush('down', {
        status: 500,
        statusText: 'Server Error',
      });
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')?.textContent).toContain(
        'Could not load the totals',
      );
      button('Retry')!.click();
      summaryAsk('2026-10-01', '2026-10-26').flush(summary());
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')).toBeNull();
      expect(root().querySelector('app-dash-kpis')).not.toBeNull();
      http.match((r) => r.url === '/api/reports/summary' || r.url === '/api/reports/monthly');
    });

    it("shows the API's refusal if one comes back anyway, instead of old totals", () => {
      http.expectOne('/api/accounts').flush([]);
      summaryAsk('2026-10-01', '2026-10-26').flush(
        { detail: { code: 'range_too_long', message: 'Choose up to one year.' } },
        { status: 400, statusText: 'Bad Request' },
      );
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')?.textContent).toContain(
        'Choose up to one year.',
      );
      expect(root().querySelector('app-dash-kpis')).toBeNull();
      http.match((r) => r.url === '/api/reports/summary' || r.url === '/api/reports/monthly');
    });
  });

  describe('the page', () => {
    beforeEach(() => start());

    it('has the title with its info icon, and the account and dates at the top, with no Import button of its own', () => {
      expect(flat(root().querySelector('h1'))).toBe('Overview');
      expect(root().querySelector('button[aria-label="About the Overview"]')).not.toBeNull();
      expect(
        root().querySelector('app-date-range button[aria-label^="1–26 Oct 2026"]'),
      ).not.toBeNull();
      expect(button('Import statement')).toBeUndefined();
    });

    it('says what was spent, and how it compares with the month before, in the hero', () => {
      expect(flat(root().querySelector('app-dash-hero .eyebrow'))).toBe('Spent in 1–26 Oct 2026');
      expect(flat(root().querySelector('app-dash-hero .figure'))).toBe('₹5,000');
      expect(flat(root().querySelector('app-dash-hero .lede'))).toContain('The same as 1–26 Sep.');
    });

    it('lists the summary, what needs you, the breakdown, what is left out, the months and the statements, in that order', () => {
      const order = [
        'app-dash-hero',
        'app-dash-kpis',
        'app-dash-needs',
        'app-dash-categories',
        'app-dash-left-out',
        'app-dash-trend',
        'app-dash-coverage',
      ];
      const all = [...root().querySelectorAll(order.join(','))].map((e) => e.tagName.toLowerCase());
      expect(all).toEqual(order);
    });

    it('shows the months that were asked for', () => {
      expect(root().querySelectorAll('.chart g.col').length).toBe(2);
    });

    it('shows the bank and last four digits of an account under its name', () => {
      expect(flat(root().querySelector('app-dash-coverage .nm'))).toBe('Test SavingsHDFC ••0001');
    });
  });

  describe('the sentence under the figure', () => {
    const lede = () => flat(root().querySelector('app-dash-hero .lede'));

    it('says how much more or less than the month before', () => {
      start(
        summary(),
        summary({
          expense: group([{ key: 'groceries', label: 'Groceries', count: 1, amount_paise: 400_000 }]),
        }),
      );
      expect(lede()).toContain('₹1,000.00 more than 1–26 Sep.');
    });

    it('counts the suggested transfers in the spends by the lines own amounts, not the links', () => {
      start(
        summary({
          pending: { count: 3, amount_paise: 900_000 }, // links: a link counts once whichever leg is in the range
          expense: group([
            { key: 'groceries', label: 'Groceries', count: 3, amount_paise: 300_000, pending_count: 2, pending_paise: 200_000 },
          ]),
        }),
      );
      expect(lede()).toContain('2 suggested transfers (₹2,000.00) are counted until you decide.');
      expect(lede()).not.toContain('9,000');
    });

    it('says it in the singular for one', () => {
      start(
        summary({
          expense: group([
            { key: 'groceries', label: 'Groceries', count: 1, amount_paise: 100_000, pending_count: 1, pending_paise: 100_000 },
          ]),
        }),
      );
      expect(lede()).toContain('1 suggested transfer (₹1,000.00) is counted');
    });

    it('says only the figure when the month before cannot be read, and says why', () => {
      start(summary(), null);
      expect(lede()).not.toContain('The same as');
      expect(root().querySelector('.kd .faint')).toBeNull();
      expect(flat(root().querySelector('[data-test="comparison-note"]'))).toBe(
        '1–26 Sep could not be loaded, so there is nothing to compare with.',
      );
    });
  });

  describe('a new range', () => {
    beforeEach(() => start());

    it('is asked for in every card: the totals, the period before and the months', () => {
      root().querySelector<HTMLButtonElement>('button[aria-label="Earlier dates"]')!.click();
      fixture.detectChanges();
      expect(root().querySelector('[role="status"]')?.textContent).toContain('Loading');
      summaryAsk('2026-09-01', '2026-09-30');
      summaryAsk('2026-08-01', '2026-08-31');
      const [within, before] = monthsAsks();
      expect(dates(within)).toBe('2026-09-01..2026-09-30');
      expect(dates(before)).toBe('2026-04-01..2026-08-31');
    });
  });

  describe('choosing a figure', () => {
    beforeEach(() => start());

    it('changes the categories and the months below it, with no new request', () => {
      root().querySelector<HTMLButtonElement>('[role="tab"][data-kind="income"]')!.click();
      fixture.detectChanges();
      expect(flat(root().querySelector('app-dash-categories h2'))).toBe('Income by source');
      expect(flat(root().querySelector('app-dash-trend h2'))).toBe('Income by month');
      noSummaryAsk();
      noMonthsAsk();
    });
  });

  describe('the months chart failing', () => {
    it('says so and asks only for the months again on Retry', () => {
      http.expectOne('/api/accounts').flush([]);
      summaryAsk('2026-10-01', '2026-10-26').flush(summary());
      summaryAsk('2026-09-01', '2026-09-26').flush(summary());
      const [within, before] = monthsAsks();
      within.flush({ months: [] });
      before.flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(root().querySelector('app-dash-trend [role="alert"]')?.textContent).toContain(
        'Could not load the months',
      );
      expect(root().querySelector('app-dash-kpis')).not.toBeNull();
      buttonIn(root().querySelector('app-dash-trend')!, 'Retry')!.click();
      noSummaryAsk();
      expect(monthsAsks().length).toBe(2);
    });
  });

  describe('a line opens its rows', () => {
    const TX = '/api/transactions?limit=50&offset=0&date_from=2026-10-01&date_to=2026-10-26';
    const dialog = () => document.querySelector('app-line-rows') as HTMLElement | null;
    const nameButton = (scope: ParentNode, label: string) =>
      [...scope.querySelectorAll<HTMLButtonElement>('button')].find(
        (b) => b.textContent?.trim() === label,
      )!;
    const RANGE = { from: '2026-10-01', to: '2026-10-26' };

    beforeEach(() => start());

    // The dialog's list asks for the accounts, the categories and the first page of exactly this line.
    function listArrives(query: string, count: number) {
      http.expectOne('/api/accounts').flush([account()]);
      http.expectOne('/api/categories').flush([category({ key: 'groceries', label: 'Groceries' })]);
      const items = Array.from({ length: count }, (_, i) =>
        txn({ id: i + 1, description: 'Test Shop ' + (i + 1) }),
      );
      http.expectOne(TX + query).flush(page(items, { total: count }));
      tick();
      fixture.detectChanges();
    }

    function openLine(scope: ParentNode, label: string, query: string, count: number) {
      nameButton(scope, label).click();
      tick();
      listArrives(query, count);
    }

    // Opens the rows of the left-out line for money moved between own accounts.
    const openMoved = () =>
      openLine(
        root().querySelector('app-dash-left-out')!,
        'Confirmed transfers',
        '&transfer=confirmed',
        2,
      );

    // Saves a note on the first row of the open dialog: a change the dashboard has to hear about.
    function saveNoteOnFirstRow() {
      dialog()!.querySelector<HTMLButtonElement>('.list .row')!.click();
      fixture.detectChanges();
      http.expectOne('/api/people').flush({ items: [] });
      http
        .match((r) => r.url.startsWith('/api/people/row-suggestions'))
        .forEach((r) => r.flush({ items: [] }));
      tick();
      typeInto(document.querySelector<HTMLTextAreaElement>('#d-note-text')!, 'Test note text');
      document
        .querySelector<HTMLButtonElement>('app-tx-detail button[aria-label="Close"]')!
        .click();
      tick();
      http.expectOne('/api/transactions/1').flush(txn({ id: 1, note: 'Test note text' }));
      tick();
    }

    it('makes each category a button that says what it opens', () => {
      const b = nameButton(root().querySelector('app-dash-categories')!, 'Groceries');
      expect(b.getAttribute('aria-label')).toBe('Show the 3 rows of Groceries');
    });

    it('opens Transactions on the range, the spends and the category of a spending line', () => {
      const go = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
      nameButton(root().querySelector('app-dash-categories')!, 'Groceries').click();
      expect(go).toHaveBeenCalledWith(['/transactions'], {
        queryParams: { ...RANGE, kind: 'spend', category: 'groceries' },
      });
      expect(dialog()).toBeNull();
    });

    it('opens Transactions on the days of a month of the history chart, for its figure', () => {
      const go = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
      const trend = fixture.debugElement.query(By.directive(DashTrend))
        .componentInstance as DashTrend;
      trend.openMonth.emit({ kind: 'income', from: '2026-09-01', to: '2026-09-30' });
      expect(go).toHaveBeenCalledWith(['/transactions'], {
        queryParams: { from: '2026-09-01', to: '2026-09-30', kind: 'income' },
      });
    });

    it('opens the income side for an income source', () => {
      root().querySelector<HTMLButtonElement>('[role="tab"][data-kind="income"]')!.click();
      fixture.detectChanges();
      const go = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
      nameButton(root().querySelector('app-dash-categories')!, 'Salary').click();
      expect(go).toHaveBeenCalledWith(['/transactions'], {
        queryParams: { ...RANGE, kind: 'income', category: 'salary' },
      });
    });

    it('opens the untagged spends from the untagged line and from Needs you', () => {
      const go = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
      nameButton(root().querySelector('app-dash-categories')!, 'Untagged').click();
      nameButton(root().querySelector('app-dash-needs')!, 'Set categories').click();
      const untagged = { queryParams: { ...RANGE, kind: 'spend', category: '@uncategorised' } };
      expect(go.mock.calls).toEqual([
        [['/transactions'], untagged],
        [['/transactions'], untagged],
      ]);
    });

    it('asks only for confirmed transfers on the line for money moved between accounts, and shows both sides', () => {
      openMoved();
      expect(flat(dialog())).toContain('2 rows · debit ₹2,500.00 · credit ₹2,500.00');
    });

    it('opens a payee on Transactions, on the range and the investments, searched by its name', () => {
      root().querySelector<HTMLButtonElement>('[role="tab"][data-kind="invest"]')!.click();
      fixture.detectChanges();
      const go = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
      nameButton(root().querySelector('app-dash-categories')!, 'Test Fund One').click();
      expect(go).toHaveBeenCalledWith(['/transactions'], {
        queryParams: { ...RANGE, kind: 'invest', q: 'Test Fund One' },
      });
      expect(dialog()).toBeNull();
    });

    it('closes with the Close button and leaves the totals alone when nothing changed', () => {
      openMoved();
      buttonIn(dialog()!, 'Close')!.click();
      tick();
      expect(dialog()).toBeNull();
      noSummaryAsk();
      noMonthsAsk();
    });

    it('reads the totals and the months again, in place, when a row was changed in the dialog', () => {
      openMoved();
      saveNoteOnFirstRow();
      noSummaryAsk(); // not yet: the dialogs are still open
      TestBed.inject(Dialog).closeAll();
      tick();
      const r = summaryAsk('2026-10-01', '2026-10-26');
      // The change may reach the month before too, so that is read again with them.
      const prev = summaryAsk('2026-09-01', '2026-09-26');
      const [within] = monthsAsks();
      expect(dates(within)).toBe('2026-10-01..2026-10-26');
      fixture.detectChanges();
      expect(root().querySelector('[role="status"]')).toBeNull(); // the totals stay on screen while it loads
      expect(root().querySelector('.chart rect.bar')).not.toBeNull();
      r.flush(
        summary({
          expense: group([
            { key: 'groceries', label: 'Groceries', count: 2, amount_paise: 200_000 },
          ]),
        }),
      );
      prev.flush(
        summary({
          date_from: '2026-09-01',
          expense: group([{ key: 'groceries', label: 'Groceries', count: 1, amount_paise: 50_000 }]),
        }),
      );
      fixture.detectChanges();
      expect(flat(root().querySelector('app-dash-hero .figure'))).toBe('₹2,000');
      expect(flat(root().querySelector('app-dash-hero'))).toContain('₹1,500.00 more than');
    });

    it('keeps the totals when the quiet reload fails, and says from when they are and for what', () => {
      openMoved();
      saveNoteOnFirstRow();
      TestBed.inject(Dialog).closeAll();
      tick();
      summaryAsk('2026-10-01', '2026-10-26').flush('down', {
        status: 500,
        statusText: 'Server Error',
      });
      summaryAsk('2026-09-01', '2026-09-26').flush(summary({ date_from: '2026-09-01' }));
      monthsAsks()[0].flush('down', { status: 500, statusText: 'Server Error' }); // the other ask is cancelled with it
      fixture.detectChanges();
      expect(flat(root().querySelector('app-dash-hero .figure'))).toBe('₹5,000');
      expect(flat(root().querySelector('[data-test="stale"]'))).toBe(
        'Could not refresh. These figures were loaded at 12:00 for 1–26 Oct 2026, all accounts.Retry',
      );
      expect(root().querySelector('[data-test="load-error"]')).toBeNull();
    });

    it('reads again in place from Retry on the note, and the note goes when it works', () => {
      openMoved();
      saveNoteOnFirstRow();
      TestBed.inject(Dialog).closeAll();
      tick();
      summaryAsk('2026-10-01', '2026-10-26').flush('down', { status: 500, statusText: 'Server Error' });
      summaryAsk('2026-09-01', '2026-09-26').flush(summary({ date_from: '2026-09-01' }));
      monthsAsks()[0].flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      buttonIn(root().querySelector('[data-test="stale"]')!, 'Retry')!.click();
      summaryAsk('2026-10-01', '2026-10-26').flush(summary());
      summaryAsk('2026-09-01', '2026-09-26').flush(summary({ date_from: '2026-09-01' }));
      monthsAsks().forEach((m) => m.flush({ months: [month('2026-10', '2026-10-01', '2026-10-26', 150_000)] }));
      fixture.detectChanges();
      expect(root().querySelector('[data-test="stale"]')).toBeNull();
      expect(root().querySelector('[role="status"]')).toBeNull();
    });
  });

  it('shows the suggested transfers that wait as a part of the spends, and opens the Transfers page from it', () => {
    start(
      summary({
        expense: group([
          {
            key: 'groceries',
            label: 'Groceries',
            count: 3,
            amount_paise: 300_000,
            pending_count: 1,
            pending_paise: 100_000,
          },
        ]),
      }),
    );
    const go = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    const open = [
      ...root().querySelectorAll<HTMLButtonElement>('app-dash-categories .name'),
    ].find((b) => b.textContent?.includes('Suggested transfers'))!;
    expect(flat(open.closest('li'))).toContain('waiting');
    open.click();
    expect(go).toHaveBeenCalledWith(['/transfers']);
  });

  describe('financial correctness', () => {
    const gap = (name: string, ...missing: [string, string][]) => ({
      account_id: 1,
      account_name: name,
      last_covered: null,
      missing: missing.map(([date_from, date_to]) => ({ date_from, date_to })),
    });
    const hero = () => root().querySelector('app-dash-hero')!;
    const warning = () => flat(root().querySelector('[data-test="coverage-warning"]'));

    describe('the headline, the categories, the tiles and what is left out agree', () => {
      const paise = (t: string) => Math.round(parseFloat(t.replace(/[₹,]/g, '')) * 100);

      it('adds the category lines to the headline figure, and their shares to 100%', () => {
        start(
          summary({
            expense: group([
              { key: 'groceries', label: 'Groceries', count: 3, amount_paise: 1_295_000 },
              { key: 'rent', label: 'Rent', count: 1, amount_paise: 1_000_000 },
              { key: null, label: 'Untagged', count: 2, amount_paise: 333_333 },
            ]),
          }),
        );
        const headline = paise(flat(hero().querySelector('.figure')));
        const rows = [...root().querySelectorAll('app-dash-categories .rr')];
        expect(rows.map((r) => paise(flat(r.querySelector('.am')))).reduce((a, b) => a + b, 0)).toBe(headline);
        const shares = rows.map((r) => parseFloat(flat(r.querySelector('.pc'))));
        expect(Math.abs(shares.reduce((a, b) => a + b, 0) - 100)).toBeLessThanOrEqual(0.1 * rows.length);
        expect(root().querySelector('app-dash-kpis')).not.toBeNull();
      });

      it('has the tiles add up: income less spends less invested is the left over figure', () => {
        start(summary());
        const f = (sel: string) => paise(flat(root().querySelector(sel)!.querySelector('.kv')));
        const income = f('app-dash-kpis [data-kind="income"]');
        const invested = f('app-dash-kpis [data-kind="invest"]');
        const left = f('app-dash-kpis [data-kind="left"]');
        const spent = paise(flat(hero().querySelector('.figure')));
        expect(income - spent - invested).toBe(left);
      });

      it.each([
        ['a surplus', 13_500_000, 4_000_000, 1_000_000],
        ['a deficit', 13_500_000, 12_950_000, 2_500_000],
        ['no income', 0, 1_240_000, 0],
      ])('keeps the categories at 100%% of the spends, and the tiles consistent, for %s', (_n, inc, spent, invd) => {
        start(
          summary({
            income: inc ? group([{ key: 'salary', label: 'Salary', count: 1, amount_paise: inc }]) : group(),
            expense: group([
              { key: 'rent', label: 'Rent', count: 1, amount_paise: Math.round(spent * 0.6) },
              { key: 'groceries', label: 'Groceries', count: 2, amount_paise: spent - Math.round(spent * 0.6) },
            ]),
            investment: {
              invested: { ...group(invd ? [{ key: 'investments', label: 'Investments', count: 1, amount_paise: invd }] : []), payees: [] },
              redeemed: group(),
            },
          }),
        );
        const rows = [...root().querySelectorAll('app-dash-categories .rr')];
        expect(rows.map((r) => paise(flat(r.querySelector('.am')))).reduce((a, b) => a + b, 0)).toBe(spent);
        expect(Math.abs(rows.map((r) => parseFloat(flat(r.querySelector('.pc')))).reduce((a, b) => a + b, 0) - 100)).toBeLessThanOrEqual(0.2);
        const kv = (k: string) => paise(flat(root().querySelector(`app-dash-kpis [data-kind="${k}"] .kv`)));
        // Left over is income less what went out when positive, and the deficit (as an amount) when not
        expect(kv('left')).toBe(Math.abs(inc - spent - invd));
        expect(kv('income')).toBe(inc);
        expect(paise(flat(hero().querySelector('.figure')))).toBe(spent);
      });

      it('shows the excluded totals as the lines hold them, and keeps them out of the headline', () => {
        const s = summary();
        start(s);
        const excluded = s.excluded.lines.reduce((t, l) => t + Math.max(l.debit_paise, l.credit_paise), 0);
        expect(flat(root().querySelector('app-dash-left-out .amt'))).toBe('₹2,500.00');
        expect(excluded).toBe(250_000);
        expect(paise(flat(hero().querySelector('.figure')))).toBe(s.expense.total_paise);
      });
    });

    describe('the warning near the figure and the statements card say the same', () => {
      it('names the account and days in both, from the same data', () => {
        start(summary({ coverage: [gap('Test Savings', ['2026-10-20', '2026-10-26'])] }));
        expect(warning()).toContain('Not complete: no statement for Test Savings 20–26 Oct.');
        expect(flat(root().querySelector('app-dash-coverage .finding'))).toContain('Test Savings 20–26 Oct');
        expect(flat(root().querySelector('app-dash-needs [data-need="gaps"]'))).toContain('20–26 Oct');
      });

      it('is not there when every day is covered, and the card says so', () => {
        start(summary());
        expect(root().querySelector('[data-test="coverage-warning"]')).toBeNull();
        expect(root().querySelector('[data-test="coverage-complete"]')).not.toBeNull();
        expect(root().querySelector('app-dash-needs [data-need="gaps"]')).toBeNull();
      });

      it('says a figure of zero is no data when no statement covers the range', () => {
        start(summary({ coverage: [gap('Test Savings', ['2026-10-01', '2026-10-26'])] }));
        expect(warning()).toContain('No statement covers this range.');
        expect(warning()).toContain('means no data, not no spending');
      });

      it('opens the statements card from See statements', () => {
        start(summary({ coverage: [gap('Test Savings', ['2026-10-20', '2026-10-26'])] }));
        expect(root().querySelector('app-dash-coverage .disc')?.getAttribute('aria-expanded')).toBe('false');
        buttonIn(hero(), 'See statements')!.click();
        fixture.detectChanges();
        expect(root().querySelector('app-dash-coverage .disc')?.getAttribute('aria-expanded')).toBe('true');
      });
    });

    describe('a comparison that is not like for like', () => {
      it('says why, and draws no change as good or bad, when the earlier month lacks statements', () => {
        start(
          summary({ expense: group([{ key: 'groceries', label: 'Groceries', count: 1, amount_paise: 100_000 }]) }),
          summary({ date_from: '2026-09-01', date_to: '2026-09-26', coverage: [gap('Test Savings', ['2026-09-01', '2026-09-10'])] }),
        );
        expect(flat(hero().querySelector('.lede'))).toContain('Not like for like: statements are missing for part of 1–26 Sep.');
        expect(root().querySelector('app-dash-kpis .kd .good, app-dash-kpis .kd .bad')).toBeNull();
        expect(root().querySelector('[data-test="comparison-note"]')).not.toBeNull();
      });

      it('does not compare with an earlier period that has no statements: its zero is no data', () => {
        start(summary(), summary({ date_from: '2026-09-01', date_to: '2026-09-26', coverage: [gap('Test Savings', ['2026-09-01', '2026-09-26'])] }));
        expect(flat(hero().querySelector('.lede'))).toContain('No statements cover 1–26 Sep');
        expect(flat(hero().querySelector('.lede'))).not.toContain('less than');
        expect(flat(hero().querySelector('.lede'))).not.toContain('more than');
        expect([...root().querySelectorAll('app-dash-kpis .kd')].map((e) => flat(e))).toEqual(['', '', '']);
      });
    });

    describe('what needs you says what it counted', () => {
      it('says an all-clear for the range and account on show, and what it did not check by them', () => {
        start(summary({ expense: group([{ key: 'groceries', label: 'Groceries', count: 1, amount_paise: 100_000 }]) }));
        const clear = flat(root().querySelector('[data-test="all-clear"]'));
        expect(clear).toContain('All clear for 1–26 Oct 2026');
        expect(clear).toContain('across all accounts and dates');
      });

      it('names the account in the all-clear when the page is narrowed to one', () => {
        start(summary({ expense: group([{ key: 'groceries', label: 'Groceries', count: 1, amount_paise: 100_000 }]) }));
        const field = root().querySelector<HTMLSelectElement>('select[aria-label="Account"]')!;
        field.value = '1';
        field.dispatchEvent(new Event('change'));
        http.match((r) => r.url.startsWith('/api/reports/')).forEach((r) =>
          r.flush(r.request.url.endsWith('monthly') ? { months: [] } : summary({ expense: group([{ key: 'groceries', label: 'Groceries', count: 1, amount_paise: 100_000 }]) })),
        );
        fixture.detectChanges();
        expect(flat(root().querySelector('[data-test="all-clear"]'))).toContain('in Test Savings');
      });
    });

    describe('a range with nothing recorded', () => {
      const empty = () =>
        summary({
          expense: group(),
          income: group(),
          excluded: { count: 0, debit_paise: 0, credit_paise: 0, lines: [] },
          investment: { invested: { ...group(), payees: [] }, redeemed: group() },
          coverage: [{ account_id: 1, account_name: 'Test Savings', last_covered: '2026-09-27', missing: [{ date_from: '2026-10-01', date_to: '2026-10-26' }] }],
        });

      it('says where the last statement ends, offers that month and the import, and shows no figures', () => {
        start(empty());
        const card = flat(root().querySelector('[data-test="empty-period"]'));
        expect(card).toContain('Nothing recorded for 1–26 Oct 2026');
        expect(card).toContain('Your latest statement ends on 27 Sep 2026');
        expect(card).toContain('Show Sep 2026');
        expect(root().querySelector('app-dash-hero')).toBeNull();
        expect(root().querySelector('app-dash-left-out')).toBeNull();
        expect(root().querySelector('app-dash-coverage')).not.toBeNull();
      });
    });

    describe('failures', () => {
      it('shows only the failure, no figures and no claim about earlier ones, when the first load fails', () => {
        http.expectOne('/api/accounts').flush([]);
        summaryAsk('2026-10-01', '2026-10-26').flush('down', { status: 500, statusText: 'Server Error' });
        fixture.detectChanges();
        expect(root().querySelector('[data-test="load-error"]')).not.toBeNull();
        expect(root().querySelector('[data-test="stale"]')).toBeNull();
        expect(text()).not.toContain('loaded at');
        expect(root().querySelector('.skeleton')).toBeNull();
        expect(root().querySelector('app-dash-hero')).toBeNull();
        http.match((r) => r.url.startsWith('/api/reports/'));
      });

      it('shows no figures from the range before when a changed range fails to load', () => {
        start();
        root().querySelector<HTMLButtonElement>('button[aria-label="Earlier dates"]')!.click();
        fixture.detectChanges();
        summaryAsk('2026-09-01', '2026-09-30').flush('down', { status: 500, statusText: 'Server Error' });
        fixture.detectChanges();
        expect(root().querySelector('[data-test="load-error"]')).not.toBeNull();
        expect(root().querySelector('app-dash-hero')).toBeNull();
        expect(root().querySelector('[data-test="stale"]')).toBeNull();
        http.match((r) => r.url.startsWith('/api/reports/'));
      });

      it('keeps the totals and says the comparison is missing when only the earlier period fails', () => {
        start(summary(), null);
        expect(root().querySelector('app-dash-hero')).not.toBeNull();
        expect(root().querySelector('[data-test="load-error"]')).toBeNull();
        expect(root().querySelector('app-dash-trend .chart g.col')).not.toBeNull();
      });

      it('leaves no loading placeholder behind when the months fail', () => {
        http.expectOne('/api/accounts').flush([]);
        summaryAsk('2026-10-01', '2026-10-26').flush(summary());
        summaryAsk('2026-09-01', '2026-09-26').flush(summary());
        const [within, before] = monthsAsks();
        within.flush({ months: [] });
        before.flush('down', { status: 500, statusText: 'Server Error' });
        fixture.detectChanges();
        expect(root().querySelector('.skeleton')).toBeNull();
        expect(root().querySelector('app-dash-hero')).not.toBeNull();
      });
    });

    describe('a slow answer for an earlier choice', () => {
      it('never replaces the figures of the range asked for since', () => {
        http.expectOne('/api/accounts').flush([]);
        const first = summaryAsk('2026-10-01', '2026-10-26');
        summaryAsk('2026-09-01', '2026-09-26');
        monthsAsks();
        root().querySelector<HTMLButtonElement>('button[aria-label="Earlier dates"]')!.click();
        fixture.detectChanges();
        expect(first.cancelled).toBe(true);
        summaryAsk('2026-09-01', '2026-09-30').flush(
          summary({ date_from: '2026-09-01', date_to: '2026-09-30', expense: group([{ key: 'rent', label: 'Rent', count: 1, amount_paise: 700_000 }]) }),
        );
        summaryAsk('2026-08-01', '2026-08-31').flush(summary({ date_from: '2026-08-01' }));
        monthsAsks().forEach((m) => m.flush({ months: [] }));
        fixture.detectChanges();
        expect(flat(hero().querySelector('.figure'))).toBe('₹7,000');
      });
    });
  });

  describe('the account filter', () => {
    const two = [
      account({ id: 1, name: 'Test Savings', bank: 'HDFC', account_no_masked: 'XXXX0001' }),
      account({ id: 2, name: 'Test Card', bank: 'HDFC', account_no_masked: 'XXXX0002' }),
    ];
    const field = () => root().querySelector<HTMLSelectElement>('select[aria-label="Account"]')!;

    function open() {
      http.expectOne('/api/accounts').flush(two);
      summaryAsk('2026-10-01', '2026-10-26').flush(summary());
      summaryAsk('2026-09-01', '2026-09-26').flush(summary({ date_from: '2026-09-01' }));
      const [within, earlier] = monthsAsks();
      within.flush({ months: [month('2026-10', '2026-10-01', '2026-10-26', 150_000)] });
      earlier.flush({ months: [month('2026-09', '2026-09-01', '2026-09-30', 200_000)] });
      fixture.detectChanges();
    }

    function choose(id: string) {
      field().value = id;
      field().dispatchEvent(new Event('change'));
    }

    // What the page asks for once an account is chosen: all three reads, each with the account.
    function answerFor(id: string) {
      const asks = http.match((r) => r.url.startsWith('/api/reports/'));
      expect(asks.length).toBe(4);
      expect(asks.every((r) => r.request.params.get('account_id') === id)).toBe(true);
      asks.forEach((r) => r.flush(r.request.url.endsWith('monthly') ? { months: [] } : summary()));
      fixture.detectChanges();
    }

    it('offers all accounts and each account, with all chosen to begin with', () => {
      open();
      expect([...field().options].map((o) => o.textContent?.trim())).toEqual([
        'All accounts',
        'Test Savings',
        'Test Card',
      ]);
      expect(field().value).toBe('');
    });

    it('asks for the totals, the period before and the months of the account chosen, and says whose they are', () => {
      open();
      choose('2');
      answerFor('2');
      expect(text()).toContain('from Test Card');
      choose('');
      const asks = http.match((r) => r.url.startsWith('/api/reports/'));
      expect(asks.every((r) => !r.request.params.has('account_id'))).toBe(true);
      asks.forEach((r) => r.flush(r.request.url.endsWith('monthly') ? { months: [] } : summary()));
    });

    it('carries the account to the rows a month, a line or the untagged button opens', () => {
      open();
      choose('2');
      answerFor('2');
      const go = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
      const trend = fixture.debugElement.query(By.directive(DashTrend))
        .componentInstance as DashTrend;
      trend.openMonth.emit({ kind: 'spend', from: '2026-10-01', to: '2026-10-26' });
      expect(go).toHaveBeenCalledWith(['/transactions'], {
        queryParams: { from: '2026-10-01', to: '2026-10-26', kind: 'spend', account: '2' },
      });
    });
  });
});
