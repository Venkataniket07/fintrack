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

    it('has the title with its info icon, and the dates and Import statement at the top', () => {
      expect(flat(root().querySelector('h1'))).toBe('Dashboard');
      expect(root().querySelector('button[aria-label="About the Dashboard"]')).not.toBeNull();
      expect(
        root().querySelector('app-date-range button[aria-label^="1–26 Oct 2026"]'),
      ).not.toBeNull();
      expect(button('Import statement')).toBeDefined();
    });

    it('says in one line what was spent and how it compares with the month before', () => {
      expect(flat(root().querySelector('.sub'))).toBe(
        'You spent ₹5,000.00 in 1–26 Oct 2026, the same as 1–26 Sep.',
      );
    });

    it('lists the figures, the categories, the months, what is left out and the statements, in that order', () => {
      const order = [
        'app-dash-kpis',
        'app-dash-categories',
        'app-dash-trend',
        'app-dash-left-out',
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

  describe('the sentence under the title', () => {
    it('says how much more or less than the month before', () => {
      start(
        summary(),
        summary({
          expense: group([
            { key: 'groceries', label: 'Groceries', count: 1, amount_paise: 400_000 },
          ]),
        }),
      );
      expect(flat(root().querySelector('.sub'))).toBe(
        'You spent ₹5,000.00 in 1–26 Oct 2026, ₹1,000.00 more than 1–26 Sep.',
      );
    });

    it('says how many suggested transfers wait, with the amount', () => {
      start(summary({ pending: { count: 2, amount_paise: 450_000 } }));
      expect(flat(root().querySelector('.sub'))).toContain(
        '₹4,500.00 of it is 2 possible transfers waiting for you.',
      );
    });

    it('says it in the singular for one', () => {
      start(summary({ pending: { count: 1, amount_paise: 100_000 } }));
      expect(flat(root().querySelector('.sub'))).toContain(
        '₹1,000.00 of it is 1 possible transfer waiting for you.',
      );
    });

    it('says what was spent alone when the month before cannot be read', () => {
      start(summary(), null);
      expect(flat(root().querySelector('.sub'))).toBe('You spent ₹5,000.00 in 1–26 Oct 2026.');
      expect(root().querySelector('.kd .faint')).toBeNull();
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
      expect(flat(root().querySelector('app-dash-trend h2'))).toBe('Income history');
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
        'Moved between your own accounts',
        '&transfer=confirmed',
        2,
      );

    // Saves a note on the first row of the open dialog: a change the dashboard has to hear about.
    function saveNoteOnFirstRow() {
      dialog()!.querySelector<HTMLButtonElement>('.list .row')!.click();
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

    it('opens the untagged spends from Set categories, in the ring card and in the left-out card', () => {
      const go = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
      nameButton(root().querySelector('app-dash-categories')!, 'Set categories').click();
      nameButton(root().querySelector('app-dash-left-out')!, 'Set categories').click();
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
      fixture.detectChanges();
      expect(flat(root().querySelector('app-dash-kpis .kv'))).toBe('₹2,000');
    });

    it('keeps the totals when the quiet reload fails', () => {
      openMoved();
      saveNoteOnFirstRow();
      TestBed.inject(Dialog).closeAll();
      tick();
      summaryAsk('2026-10-01', '2026-10-26').flush('down', {
        status: 500,
        statusText: 'Server Error',
      });
      monthsAsks()[0].flush('down', { status: 500, statusText: 'Server Error' }); // the other ask is cancelled with it
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')).toBeNull();
      expect(flat(root().querySelector('app-dash-kpis .kv'))).toBe('₹5,000');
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
      ...root().querySelectorAll<HTMLButtonElement>('app-dash-categories tbody button'),
    ].find((b) => b.textContent?.includes('Possible transfer'))!;
    expect(flat(open.closest('tr'))).toContain('waiting');
    open.click();
    expect(go).toHaveBeenCalledWith(['/transfers']);
  });

  it('opens the Import popup from the button at the top', () => {
    start();
    expect(button('Import statement')).toBeDefined();
    const opens = vi.spyOn(TestBed.inject(ImportLauncher), 'open').mockResolvedValue();
    button('Import statement')!.click();
    expect(opens).toHaveBeenCalledTimes(1);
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
