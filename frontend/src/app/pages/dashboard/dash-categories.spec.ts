import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ReportLine, ReportSummary } from '../../models/report';
import { flat } from '../../testing/dialog-helpers';
import { group, investedGroup, summary } from '../../testing/report-fixture';
import { Kind } from './dash-kpis';
import { DashCategories, OpenLine } from './dash-categories';

const line = (
  key: string | null,
  label: string,
  count: number,
  amount_paise: number,
  pending_count = 0,
  pending_paise = 0,
): ReportLine => ({ key, label, count, amount_paise, pending_count, pending_paise });

describe('DashCategories (the ranked lines of the chosen figure)', () => {
  let fixture: ComponentFixture<DashCategories>;
  let opened: OpenLine[];
  let waitingOpened: number;

  function show(kind: Kind = 'spend', s: ReportSummary = summary()) {
    opened = [];
    waitingOpened = 0;
    fixture = TestBed.createComponent(DashCategories);
    fixture.componentRef.setInput('summary', s);
    fixture.componentRef.setInput('kind', kind);
    fixture.componentRef.setInput('rangeLabel', 'Oct 2026');
    fixture.componentInstance.open.subscribe((o) => opened.push(o));
    fixture.componentInstance.openWaiting.subscribe(() => waitingOpened++);
    fixture.detectChanges();
  }

  const root = () => fixture.nativeElement as HTMLElement;
  const rows = () => [...root().querySelectorAll<HTMLElement>('.rr')];
  const cells = (r: Element) => [r.querySelector('.name'), r.querySelector('.pc'), r.querySelector('.am')].map((c) => flat(c));
  const tabs = () => [...root().querySelectorAll<HTMLButtonElement>('[role="tab"]')];
  const widths = () => rows().map((r) => parseFloat((r.querySelector('.bar i') as HTMLElement).style.width));
  const paise = (text: string) => Math.round(parseFloat(text.replace(/[₹,]/g, '')) * 100);

  const nine = () =>
    summary({
      expense: group([
        line('groceries', 'Groceries', 5, 400000),
        line('rent', 'Rent', 1, 300000),
        line('travel', 'Travel', 2, 200000),
        line('fuel', 'Fuel', 2, 150000),
        line('food_dining', 'Food & Dining', 4, 100000),
        line('shopping', 'Shopping', 3, 90000),
        line('health', 'Health', 1, 80000),
        line('bills', 'Bills', 2, 70000),
        line('gifts', 'Gifts', 1, 60000),
        line('fees', 'Fees', 1, 50000),
      ]),
    });

  it('says what it is by the chosen figure', () => {
    show('spend');
    expect(flat(root().querySelector('h2'))).toBe('Spends by category');
    show('income');
    expect(flat(root().querySelector('h2'))).toBe('Income by source');
    show('invest');
    expect(flat(root().querySelector('h2'))).toBe('Invested by payee');
  });

  describe('the choice of figure', () => {
    it('is a list of three tabs, Spends first and chosen, with one stop for the keyboard', () => {
      show();
      expect(tabs().map((t) => flat(t))).toEqual(['Spends', 'Income', 'Invested']);
      expect(tabs().map((t) => t.getAttribute('aria-selected'))).toEqual(['true', 'false', 'false']);
      expect(tabs().map((t) => t.getAttribute('tabindex'))).toEqual(['0', '-1', '-1']);
    });

    it('chooses with a press and moves with the arrow keys, round the ends', () => {
      show();
      tabs()[1].click();
      fixture.detectChanges();
      expect(fixture.componentInstance.kind()).toBe('income');
      tabs()[1].dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true }));
      tabs()[0].dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true }));
      fixture.detectChanges();
      expect(fixture.componentInstance.kind()).toBe('invest');
    });
  });

  describe('spends', () => {
    beforeEach(() => show('spend'));

    it('lists the categories largest first with share and amount', () => {
      expect(rows().map(cells)).toEqual([
        ['Groceries', '60.0%', '₹3,000'],
        ['Food & Dining', '20.0%', '₹1,000'],
        ['Untagged', '20.0%', '₹1,000'],
      ]);
    });

    it('draws each bar as the line’s share of the whole, on a scale of 0 to 100', () => {
      expect(widths()).toEqual([60, 20, 20]);
    });

    it('says what the bars are and that a line opens its transactions', () => {
      expect(flat(root().querySelector('.foot'))).toContain('Bars show each line');
    });

    it('opens the rows behind a line when its name is pressed', () => {
      root().querySelector<HTMLButtonElement>('.rr .name')!.click();
      expect(opened).toHaveLength(1);
      expect(opened[0].kind).toBe('spend');
      expect(opened[0].line.key).toBe('groceries');
    });

    it('hatches the untagged line and offers it like any other', () => {
      const untagged = rows()[2];
      expect(untagged.querySelector('.sw.hatch')).not.toBeNull();
      untagged.querySelector<HTMLButtonElement>('.name')!.click();
      expect(opened[0].line.key).toBeNull();
    });
  });

  describe('the lines reconcile with the headline', () => {
    it('adds the lines to the figure the headline and tiles show, for each of the three figures', () => {
      const s = summary();
      const total = { spend: s.expense.total_paise, income: s.income.total_paise, invest: s.investment.invested.total_paise };
      for (const kind of ['spend', 'income', 'invest'] as const) {
        show(kind, s);
        const lines = rows().map((r) => paise(flat(r.querySelector('.am'))));
        expect(lines.reduce((a, b) => a + b, 0), kind).toBe(total[kind] ?? 0);
      }
    });

    it('adds the lines to the headline when Other is open, and when suggested transfers are shown apart', () => {
      const s = nine();
      s.expense = group([...s.expense.lines.slice(0, 2), line('travel', 'Travel', 2, 200000, 1, 50000), ...s.expense.lines.slice(3)]);
      show('spend', s);
      fixture.componentInstance['expanded'].set(true);
      fixture.detectChanges();
      const listed = rows().filter((r) => !r.querySelector('[aria-expanded]')); // Other itself stands for its children
      const sum = listed.map((r) => paise(flat(r.querySelector('.am')))).reduce((a, b) => a + b, 0);
      expect(sum).toBe(s.expense.total_paise);
    });

    it('has shares that add up to 100 within the rounding of one decimal', () => {
      show('spend', nine());
      fixture.componentInstance['expanded'].set(true);
      fixture.detectChanges();
      const shares = rows()
        .filter((r) => !r.querySelector('[aria-expanded]'))
        .map((r) => parseFloat(flat(r.querySelector('.pc'))));
      const sum = shares.reduce((a, b) => a + b, 0);
      expect(Math.abs(sum - 100)).toBeLessThanOrEqual(0.1 * shares.length);
    });
  });

  describe('many categories', () => {
    beforeEach(() => show('spend', nine()));

    it('lists the largest seven and the rest as Other, which is closed', () => {
      expect(rows()).toHaveLength(8);
      const other = rows()[7];
      expect(flat(other.querySelector('.name'))).toBe('Other (3)');
      expect(other.querySelector('[aria-expanded]')?.getAttribute('aria-expanded')).toBe('false');
      expect(cells(other)).toEqual(['Other (3)', '12.0%', '₹1,800']);
    });

    it('opens Other in place to list its lines under it, and groups them again', () => {
      rows()[7].querySelector<HTMLButtonElement>('.name')!.click();
      fixture.detectChanges();
      expect(rows().map((r) => flat(r.querySelector('.name')))).toEqual([
        'Groceries',
        'Rent',
        'Travel',
        'Fuel',
        'Food & Dining',
        'Shopping',
        'Health',
        'Other (3)',
        'Bills',
        'Gifts',
        'Fees',
      ]);
      expect(rows().filter((r) => r.classList.contains('child'))).toHaveLength(3);
      const fewer = [...root().querySelectorAll<HTMLButtonElement>('.fold button')].find((b) => flat(b) === 'Show fewer')!;
      fewer.click();
      fixture.detectChanges();
      expect(rows()).toHaveLength(8);
    });

    it('offers all the lines on a narrow card, five to begin with', () => {
      const more = rows().filter((r) => r.classList.contains('more'));
      expect(more).toHaveLength(3);
      const button = root().querySelector<HTMLButtonElement>('.narrow-only button')!;
      expect(flat(button)).toBe('Show all 8 lines');
      button.click();
      fixture.detectChanges();
      expect((fixture.nativeElement as HTMLElement).classList.contains('all')).toBe(true);
      expect(flat(root().querySelector('.narrow-only button'))).toBe('Show fewer');
    });
  });

  describe('suggested transfers', () => {
    it('are taken out of their lines and listed apart in amber, and open the Transfers page', () => {
      const s = summary({
        expense: group([line('groceries', 'Groceries', 3, 300000, 1, 50000), line('rent', 'Rent', 1, 200000, 1, 200000)]),
      });
      show('spend', s);
      expect(rows().map(cells)).toEqual([
        ['Groceries', '50.0%', '₹2,500'],
        ['Suggested transfers', '50.0%', '₹2,500'],
      ]);
      rows()[1].querySelector<HTMLButtonElement>('.name')!.click();
      expect(waitingOpened).toBe(1);
      expect(opened).toEqual([]);
    });
  });

  describe('invested', () => {
    it('lists the payees, and a payee with no name as No payee', () => {
      const s = summary({
        investment: {
          invested: investedGroup(
            [line('investments', 'Investments', 3, 700000)],
            [
              { party_id: 7, name: 'Test Fund One', count: 2, amount_paise: 500000 },
              { party_id: null, name: null, count: 1, amount_paise: 200000 },
            ],
          ),
          redeemed: group(),
        },
      });
      show('invest', s);
      expect(rows().map(cells)).toEqual([
        ['Test Fund One', '71.4%', '₹5,000'],
        ['No payee', '28.6%', '₹2,000'],
      ]);
    });
  });

  it('says when there is nothing in the range', () => {
    show('income', summary({ income: group() }));
    expect(rows()).toHaveLength(0);
    expect(flat(root())).toContain('No income in this range.');
  });
});
