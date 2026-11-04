import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, TestRequest, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { vi } from 'vitest';
import { ReportSummary } from '../../models/report';
import { account } from '../../testing/account-fixture';
import { buttonIn, flat, tick, type as typeInto } from '../../testing/dialog-helpers';
import { group, investedGroup, summary } from '../../testing/report-fixture';
import { category, page, txn } from '../../testing/transaction-fixture';
import { Dashboard } from './dashboard';

describe('Dashboard page', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<Dashboard>;

  async function open() {
    await TestBed.configureTestingModule({
      imports: [Dashboard],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(Dashboard);
    fixture.detectChanges();
  }

  beforeEach(async () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date(2026, 9, 26, 12, 0, 0)); // 26 Oct 2026 in this computer's calendar
    await open();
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
  const request = () => http.expectOne((r) => r.url === '/api/reports/summary');
  const asked = (r: TestRequest) => `${r.request.params.get('date_from')}..${r.request.params.get('date_to')}`;
  const noRequest = () => http.expectNone((r) => r.url === '/api/reports/summary');

  function show(s: ReportSummary = summary()) {
    request().flush(s);
    fixture.detectChanges();
  }

  function type(label: 'From' | 'To', value: string) {
    const input = [...root().querySelectorAll('label')]
      .find((l) => l.textContent?.trim().startsWith(label))!
      .querySelector('input')!;
    input.value = value;
    input.dispatchEvent(new Event('change'));
    fixture.detectChanges();
  }

  const table = (name: string) =>
    [...root().querySelectorAll('table')].find((t) => t.querySelector('caption')?.textContent?.trim() === name)!;
  const rowTexts = (t: Element) =>
    [...t.querySelectorAll('tbody tr')].map((r) =>
      [...r.children].map((c) => c.textContent?.replace(/\s+/g, ' ').trim()).join(' '),
    );

  describe('states', () => {
    it('asks for this month so far and says it is loading', () => {
      expect(root().querySelector('[role="status"]')?.textContent).toContain('Loading');
      const r = request();
      expect(asked(r)).toBe('2026-10-01..2026-10-26');
      r.flush(summary());
    });

    it('says what to do when nothing is imported', () => {
      show(summary({ has_imports: false }));
      expect(text()).toContain('Import your first statement');
      expect(root().querySelector('a[href="/imports"]')).not.toBeNull();
      expect(root().querySelector('table')).toBeNull();
    });

    it('shows a plain error with a working retry', () => {
      request().flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('Could not load the totals');
      button('Retry')!.click();
      show();
      expect(root().querySelector('[role="alert"]')).toBeNull();
      expect(text()).toContain('Left out of the totals');
    });
  });

  describe('the totals', () => {
    beforeEach(() => show());

    it('says in one sentence what the chart shows', () => {
      expect(root().querySelector('.sentence')?.textContent).toBe(
        'From 01 Oct 2026 to 26 Oct 2026: income ₹91,000.00, expense ₹5,000.00, and ₹20,000.00 put into investments (₹5,000.00 taken out).',
      );
    });

    it('pairs the chart with a table of the same figures', () => {
      expect(rowTexts(table('Totals for the period'))).toEqual([
        'Income 2 ₹91,000.00',
        'Investment put in 1 ₹20,000.00',
        'Investment taken out Not income 1 ₹5,000.00',
        'Expense 6 ₹5,000.00',
      ]);
    });

    it('draws three labelled bars, with the amounts in words for a screen reader', () => {
      const svg = root().querySelector('svg[role="img"]')!;
      const bars = [...svg.querySelectorAll('path')].map((p) => p.getAttribute('d')!);
      expect(bars.length).toBe(3);
      expect(svg.textContent).toContain('Income');
      expect(svg.textContent).toContain('₹91,000.00');
      expect(svg.querySelector('desc')?.textContent).toBe('Income ₹91,000.00; Invested ₹20,000.00; Expense ₹5,000.00');
      expect(bars[0]).not.toBe(bars[2]); // income is drawn longer than expense; the chart has its own spec
    });
  });

  describe('a period with no income, investment or expense', () => {
    it('draws no chart and says so', () => {
      show(summary({ income: group(), expense: group(), investment: { invested: investedGroup(), redeemed: group() } }));
      expect(root().querySelector('svg')).toBeNull();
      expect(text()).toContain('No income, investment or expense between 01 Oct 2026 and 26 Oct 2026.');
    });
  });

  describe('what is left out and what is pending', () => {
    it('lists the left-out rows with debit and credit, not netted', () => {
      show();
      const t = table('Rows left out of the totals');
      expect(rowTexts(t)[0]).toContain('Confirmed transfers');
      expect(rowTexts(t)[0]).toContain('Between your own accounts, confirmed by you');
      expect([...t.querySelectorAll('thead th')].map((h) => h.textContent?.trim())).toEqual(['Left out', 'Rows', 'Debit', 'Credit']);
      const total = [...t.querySelectorAll('tfoot td')].map((c) => c.textContent?.trim());
      expect(t.querySelector('tfoot th')?.textContent).toBe('Total left out');
      expect(total).toEqual(['2', '₹2,500.00', '₹2,500.00']);
      expect(text()).toContain('2 rows are not counted as income or expense');
    });

    it('says when nothing was left out', () => {
      show(summary({ excluded: { count: 0, debit_paise: 0, credit_paise: 0, lines: [] } }));
      expect(text()).toContain('Nothing was left out.');
    });

    it('names a category left out as not spending', () => {
      show(
        summary({
          excluded: {
            count: 1,
            debit_paise: 400000,
            credit_paise: 0,
            lines: [
              { reason: 'category', key: 'cash_withdrawal', label: 'Cash withdrawal', count: 1, debit_paise: 400000, credit_paise: 0 },
            ],
          },
        }),
      );
      expect(rowTexts(table('Rows left out of the totals'))).toEqual([
        'Cash withdrawal A category marked as not spending 1 ₹4,000.00 ₹0.00',
      ]);
      expect(text()).toContain('1 row is not counted');
    });

    it('counts suggested transfers not yet applied and links to them', () => {
      show(summary({ pending: { count: 2, amount_paise: 350000 } }));
      expect(text()).toContain('2 suggested transfers not yet applied (₹3,500.00)');
      expect(text()).toContain('still counted above until you confirm them');
      expect(root().querySelector('a[href="/transfers?status=suggested"]')).not.toBeNull();
    });

    it('uses the singular for one', () => {
      show(summary({ pending: { count: 1, amount_paise: 1000 } }));
      expect(text()).toContain('1 suggested transfer not yet applied');
    });

    it('says no suggestions are waiting when there are none', () => {
      show();
      expect(text()).toContain('No suggested transfers are waiting.');
    });
  });

  describe('statement coverage', () => {
    it('says nothing when every date is covered', () => {
      show();
      expect(root().querySelector('#coverage-title')).toBeNull();
    });

    it('says where the statements stop, and that it is normal while the period runs', () => {
      show(
        summary({
          coverage: [
            {
              account_id: 1,
              account_name: 'Test Savings',
              last_covered: '2026-10-20',
              missing: [{ date_from: '2026-10-21', date_to: '2026-10-26' }],
            },
          ],
        }),
      );
      expect(text()).toContain('Test Savings. Statements cover up to 20 Oct 2026.');
      expect(text()).toContain('Normal while the period is still running.');
    });

    it('flags missing days at the end of a period that is already over', () => {
      show(
        summary({
          date_from: '2026-09-01',
          date_to: '2026-09-30',
          coverage: [
            {
              account_id: 1,
              account_name: 'Test Savings',
              last_covered: '2026-09-20',
              missing: [{ date_from: '2026-09-21', date_to: '2026-09-30' }],
            },
          ],
        }),
      );
      expect(text()).toContain('Test Savings. No statement covers 21 Sep 2026 to 30 Sep 2026.');
      expect(text()).toContain('Totals for these dates may be low');
      expect(text()).not.toContain('Normal while the period is still running.');
    });

    it('flags a running period when the statements end before it starts', () => {
      show(
        summary({
          coverage: [
            {
              account_id: 1,
              account_name: 'Test Savings',
              last_covered: '2026-09-30',
              missing: [{ date_from: '2026-10-01', date_to: '2026-10-26' }],
            },
          ],
        }),
      );
      expect(text()).toContain('Test Savings. No statement covers 01 Oct 2026 to 26 Oct 2026.');
      expect(text()).toContain('Statements cover up to 30 Sep 2026.');
      expect(text()).toContain('Totals for these dates may be low');
      expect(text()).not.toContain('Normal while the period is still running.');
    });

    it('flags a hole inside the period and an account with no statement', () => {
      show(
        summary({
          coverage: [
            {
              account_id: 1,
              account_name: 'Test Savings',
              last_covered: '2026-10-26',
              missing: [{ date_from: '2026-10-05', date_to: '2026-10-09' }],
            },
            {
              account_id: 2,
              account_name: 'Test Current',
              last_covered: null,
              missing: [{ date_from: '2026-10-01', date_to: '2026-10-26' }],
            },
          ],
        }),
      );
      expect(text()).toContain('Test Savings. No statement covers 05 Oct 2026 to 09 Oct 2026.');
      expect(text()).toContain('Test Current. No statement imported for 01 Oct 2026 to 26 Oct 2026.');
      expect(text()).toContain('Totals for these dates may be low');
    });
  });

  describe('by category', () => {
    it('lists each group with its categories, amounts and shares of the group', () => {
      show();
      expect(rowTexts(table('Expense by category'))).toEqual([
        'Groceries 3 ₹3,000.00 60.0%',
        'Food & Dining 1 ₹1,000.00 20.0%',
        'Untagged 2 ₹1,000.00 20.0%',
      ]);
      expect(rowTexts(table('Income by category'))).toEqual([
        'Salary 1 ₹90,000.00 98.9%',
        'Refund 1 ₹1,000.00 1.1%',
      ]);
    });

    it('shows investment put in and taken out as two groups', () => {
      show();
      expect(rowTexts(table('Investment put in by category'))).toEqual(['Investments 1 ₹20,000.00 100.0%']);
      expect(rowTexts(table('Investment taken out by category'))).toEqual(['Investments 1 ₹5,000.00 100.0%']);
    });

    it('says when a group has nothing in the period', () => {
      show(summary({ income: group() }));
      expect(table('Income by category')).toBeUndefined();
      expect(text()).toContain('Nothing in this period.');
    });
  });

  describe('the period', () => {
    beforeEach(() => show());

    it('starts on this month, marked as chosen', () => {
      expect(button('This month')!.getAttribute('aria-pressed')).toBe('true');
      expect(button('Last month')!.getAttribute('aria-pressed')).toBe('false');
      const inputs = [...root().querySelectorAll('input[type="date"]')] as HTMLInputElement[];
      expect(inputs.map((i) => i.value)).toEqual(['2026-10-01', '2026-10-26']);
    });

    it('loads last month as a whole month', () => {
      button('Last month')!.click();
      fixture.detectChanges();
      const r = request();
      expect(asked(r)).toBe('2026-09-01..2026-09-30');
      r.flush(summary({ date_from: '2026-09-01', date_to: '2026-09-30' }));
      fixture.detectChanges();
      expect(button('Last month')!.getAttribute('aria-pressed')).toBe('true');
      expect(text()).toContain('From 01 Sep 2026 to 30 Sep 2026');
    });

    it('loads the dates the user types', () => {
      type('From', '2026-08-15');
      const r = request();
      expect(asked(r)).toBe('2026-08-15..2026-10-26');
      r.flush(summary());
    });

    it('accepts a range of a year minus a day', () => {
      type('From', '2025-10-27');
      const r = request();
      expect(asked(r)).toBe('2025-10-27..2026-10-26');
      r.flush(summary());
    });

    it('does not send a range over a year, and says why beside the dates', () => {
      type('From', '2025-10-26');
      noRequest();
      expect(root().querySelector('#period-problem')?.textContent).toContain('Choose up to one year');
      expect(root().querySelector('input[type="date"]')!.getAttribute('aria-invalid')).toBe('true');
    });

    it('does not send a start after the end', () => {
      type('To', '2026-09-30');
      noRequest();
      expect(root().querySelector('#period-problem')?.textContent).toContain('The start date is after the end date.');
    });

    it('does not send a cleared date', () => {
      type('To', '');
      noRequest();
      expect(root().querySelector('#period-problem')?.textContent).toContain('Choose both dates.');
    });

    it('clears the message once the dates are right again', () => {
      type('From', '2025-10-26');
      type('From', '2025-10-27');
      request().flush(summary());
      fixture.detectChanges();
      expect(root().querySelector('#period-problem')).toBeNull();
    });

    it("shows the API's refusal if one comes back anyway, instead of old totals", () => {
      type('From', '2026-08-15');
      request().flush(
        { detail: { code: 'range_too_long', message: 'Choose up to one year.' } },
        { status: 400, statusText: 'Bad Request' },
      );
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('Choose up to one year.');
      expect(root().querySelector('.sentence')).toBeNull();
    });
  });

  describe('what is folded', () => {
    const fold = (title: string) =>
      [...root().querySelectorAll<HTMLDetailsElement>('details.fold')].find((d) =>
        d.querySelector('summary h2')?.textContent?.includes(title),
      )!;
    const sum = (d: Element) =>
      [...d.querySelector('summary')!.children].map((c) => c.textContent?.replace(/\s+/g, ' ').trim()).join(' ');
    const cover = (last: string, from: string, to: string, over = {}) =>
      summary({
        date_from: '2026-09-01',
        date_to: '2026-09-30',
        coverage: [{ account_id: 1, account_name: 'Test Savings', last_covered: last, missing: [{ date_from: from, date_to: to }] }],
        ...over,
      });

    it('folds what is left out into one line with its counts and amounts, closed to begin with', () => {
      show();
      const d = fold('Left out of the totals');
      expect(d.open).toBe(false);
      expect(sum(d)).toBe('Left out of the totals 2 rows left out · debit ₹2,500.00 · credit ₹2,500.00');
      expect(d.querySelector('table')).not.toBeNull();
    });

    it('opens the left-out table on a click on its line', () => {
      show();
      const d = fold('Left out of the totals');
      d.querySelector<HTMLElement>('summary')!.click();
      expect(d.open).toBe(true);
    });

    it('does not fold anything when nothing was left out', () => {
      show(summary({ excluded: { count: 0, debit_paise: 0, credit_paise: 0, lines: [] } }));
      expect(fold('Left out of the totals')).toBeUndefined();
      expect(text()).toContain('Nothing was left out.');
    });

    it('keeps the pending transfers line outside the fold, with its amount', () => {
      show(summary({ pending: { count: 1, amount_paise: 15_500_000 } }));
      const p = root().querySelector('p.problem')!;
      expect(p.closest('details')).toBeNull();
      expect(p.textContent?.replace(/\s+/g, ' ')).toContain('1 suggested transfer not yet applied (₹1,55,000.00)');
    });

    it('folds the coverage notes, closed when they are only the normal days after the last statement', () => {
      show(cover('2026-09-25', '2026-09-26', '2026-09-30', { date_to: '2026-10-30' }));
      const d = fold('Statement coverage');
      expect(d.open).toBe(false);
      expect(sum(d)).toContain('Statements end before the period does, which is normal while it is still running');
    });

    it('opens the coverage on a real gap, and counts it in its line', () => {
      show(cover('2026-09-10', '2026-09-11', '2026-09-30'));
      const d = fold('Statement coverage');
      expect(d.open).toBe(true);
      expect(sum(d)).toContain('1 gap to look at: totals for those dates may be low');
      expect(text()).toContain('Totals for these dates may be low');
    });
  });

  describe('a line opens its rows', () => {
    const TX = '/api/transactions?limit=50&offset=0&date_from=2026-10-01&date_to=2026-10-26';
    const dialog = () => document.querySelector('app-line-rows') as HTMLElement | null;
    const lineButton = (scope: ParentNode, label: string) =>
      [...scope.querySelectorAll<HTMLButtonElement>('button.line')].find((b) => b.textContent?.trim() === label)!;

    // The dialog's list asks for the accounts, the categories and the first page of exactly this line.
    function listArrives(query: string, count: number) {
      http.expectOne('/api/accounts').flush([account()]);
      http.expectOne('/api/categories').flush([category({ key: 'groceries', label: 'Groceries' })]);
      const items = Array.from({ length: count }, (_, i) => txn({ id: i + 1, description: 'Test Shop ' + (i + 1) }));
      http.expectOne(TX + query).flush(page(items, { total: count }));
      tick();
      fixture.detectChanges();
    }

    function openLine(scope: ParentNode, label: string, query: string, count: number) {
      lineButton(scope, label).click();
      tick();
      listArrives(query, count);
    }

    // Saves a note on the first row of the open dialog: a change the dashboard has to hear about.
    function saveNoteOnFirstRow() {
      dialog()!.querySelector<HTMLButtonElement>('.list .row')!.click();
      http.expectOne('/api/people').flush({ items: [] });
      http.match((r) => r.url.startsWith('/api/people/row-suggestions')).forEach((r) => r.flush({ items: [] }));
      tick();
      typeInto(document.querySelector<HTMLTextAreaElement>('#d-note-text')!, 'Test note text');
      // Closing the row sends what was typed.
      document.querySelector<HTMLButtonElement>('app-tx-detail button[aria-label="Close"]')!.click();
      tick();
      http.expectOne('/api/transactions/1').flush(txn({ id: 1, note: 'Test note text' }));
      tick();
    }

    it('makes each category line a button that says what it opens', () => {
      show();
      const b = lineButton(table('Expense by category'), 'Groceries');
      expect(b.getAttribute('aria-label')).toBe('Show the 3 rows of Groceries');
      expect(b.getAttribute('type')).toBe('button');
      expect(rowTexts(table('Expense by category'))[0]).toBe('Groceries 3 ₹3,000.00 60.0%');
    });

    it('opens the rows of a spending line with its label, period, count and amount', () => {
      show();
      openLine(table('Expense by category'), 'Groceries', '&category=groceries&transfer=not_confirmed&direction=debit', 3);
      expect(dialog()!.querySelector('h2')?.textContent).toBe('Groceries');
      expect(document.querySelector('[role="dialog"]')?.getAttribute('aria-labelledby')).toBe('line-rows-title');
      expect(flat(dialog())).toContain('01 Oct 2026 to 26 Oct 2026');
      expect(flat(dialog())).toContain('3 rows · ₹3,000.00');
    });

    it('lists as many rows as the line counts', () => {
      show();
      openLine(table('Expense by category'), 'Groceries', '&category=groceries&transfer=not_confirmed&direction=debit', 3);
      expect(dialog()!.querySelectorAll('.list .row').length).toBe(3);
      expect(flat(dialog())).toContain('Showing 1–3 of 3');
    });

    it('asks for rows with no category on the Untagged line', () => {
      show();
      openLine(table('Expense by category'), 'Untagged', '&uncategorised=true&transfer=not_confirmed&direction=debit', 2);
      expect(flat(dialog())).toContain('2 rows · ₹1,000.00');
    });

    it('asks for the credit side on an income line', () => {
      show();
      openLine(table('Income by category'), 'Salary', '&category=salary&transfer=not_confirmed&direction=credit', 1);
      expect(flat(dialog())).toContain('1 row · ₹90,000.00');
    });

    it('asks for the debit side on money put into investments', () => {
      show();
      openLine(
        table('Investment put in by category'),
        'Investments',
        '&category=investments&transfer=not_confirmed&direction=debit',
        1,
      );
      expect(flat(dialog())).not.toContain('Not income');
    });

    it('asks for the credit side on money taken out of investments, and keeps it labelled Not income', () => {
      show();
      openLine(
        table('Investment taken out by category'),
        'Investments',
        '&category=investments&transfer=not_confirmed&direction=credit',
        1,
      );
      expect(flat(dialog())).toContain('Not income');
    });

    it('asks only for confirmed transfers on the confirmed-transfer line, and shows both sides', () => {
      show();
      openLine(table('Rows left out of the totals'), 'Confirmed transfers', '&transfer=confirmed', 2);
      expect(flat(dialog())).toContain('2 rows · debit ₹2,500.00 · credit ₹2,500.00');
      expect(dialog()!.querySelectorAll('.list .row').length).toBe(2);
    });

    it('asks for a left-out category with its own category and no side', () => {
      const line = { reason: 'category' as const, key: 'groceries', label: 'Groceries', count: 1, debit_paise: 5_000, credit_paise: 0 };
      show(summary({ excluded: { count: 1, debit_paise: 5_000, credit_paise: 0, lines: [line] } }));
      openLine(table('Rows left out of the totals'), 'Groceries', '&category=groceries&transfer=not_confirmed', 1);
      expect(flat(dialog())).toContain('1 row · debit ₹50.00 · credit ₹0.00');
    });

    it('closes with the Close button and leaves the totals alone when nothing changed', () => {
      show();
      openLine(table('Expense by category'), 'Groceries', '&category=groceries&transfer=not_confirmed&direction=debit', 3);
      buttonIn(dialog()!, 'Close')!.click();
      tick();
      expect(dialog()).toBeNull();
      noRequest();
    });

    it('reads the totals again, in place, when a row was changed in the dialog', () => {
      show();
      openLine(table('Expense by category'), 'Groceries', '&category=groceries&transfer=not_confirmed&direction=debit', 3);
      saveNoteOnFirstRow();
      noRequest(); // not yet: the dialogs are still open
      TestBed.inject(Dialog).closeAll();
      tick();
      const r = request();
      expect(asked(r)).toBe('2026-10-01..2026-10-26');
      fixture.detectChanges();
      expect(root().querySelector('[role="status"]')).toBeNull(); // the totals stay on screen while it loads
      expect(text()).toContain('Groceries');
      r.flush(summary({ expense: group([{ key: 'groceries', label: 'Groceries', count: 2, amount_paise: 200_000 }]) }));
      fixture.detectChanges();
      expect(rowTexts(table('Expense by category'))).toEqual(['Groceries 2 ₹2,000.00 100.0%']);
    });

    it('keeps the totals when the quiet reload fails', () => {
      show();
      openLine(table('Expense by category'), 'Groceries', '&category=groceries&transfer=not_confirmed&direction=debit', 3);
      saveNoteOnFirstRow();
      TestBed.inject(Dialog).closeAll();
      tick();
      request().flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')).toBeNull();
      expect(rowTexts(table('Expense by category'))[0]).toBe('Groceries 3 ₹3,000.00 60.0%');
    });
  });
});
