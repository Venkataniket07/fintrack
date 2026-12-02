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
): ReportLine => ({
  key,
  label,
  count,
  amount_paise,
  pending_count: 0,
  pending_paise: 0,
});

describe('DashCategories (the ring and the table of the chosen figure)', () => {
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
  const rows = () => [...root().querySelectorAll('tbody tr:not(.fold)')];
  const cells = (r: Element) => [...r.querySelectorAll('td')].map((c) => flat(c));
  const arcs = () => root().querySelectorAll('.ring circle[data-len]');

  it('says what it is by the chosen figure, with the range beside it', () => {
    show('spend');
    expect(flat(root().querySelector('h2'))).toBe('Spends by category');
    expect(flat(root().querySelector('.meta'))).toBe('Oct 2026');
    show('income');
    expect(flat(root().querySelector('h2'))).toBe('Income by source');
    show('invest');
    expect(flat(root().querySelector('h2'))).toBe('Invested by payee');
    expect(flat(root().querySelector('th'))).toBe('Payee');
  });

  describe('spends', () => {
    beforeEach(() => show('spend'));

    it('lists the categories largest first with share, rows and amount', () => {
      expect(rows().map(cells)).toEqual([
        ['Groceries', '60.0%', '3', '₹3,000.00'],
        ['Food & Dining', '20.0%', '1', '₹1,000.00'],
        ['Untagged Set categories', '20.0%', '2', '₹1,000.00'],
      ]);
    });

    it('draws a ring of the parts, and says the total and the rows in the middle', () => {
      expect(arcs().length).toBe(3);
      expect(flat(root().querySelector('.ring .mid'))).toBe('₹5,000spends · 6 rows');
      expect(root().querySelector('.ring')?.getAttribute('role')).toBe('img');
      expect(root().querySelector('.ring')?.getAttribute('aria-label')).toBe(
        'Spends by category: Groceries ₹3,000.00, Food & Dining ₹1,000.00, Untagged ₹1,000.00',
      );
    });

    it('opens the rows of a category by its name', () => {
      root().querySelector<HTMLButtonElement>('tbody tr button')!.click();
      expect(opened.map((o) => [o.kind, o.line.label])).toEqual([['spend', 'Groceries']]);
    });

    it('offers to set categories on the untagged line, which opens its rows too', () => {
      const set = [...root().querySelectorAll<HTMLButtonElement>('button')].find(
        (b) => b.textContent?.trim() === 'Set categories',
      )!;
      set.click();
      expect(opened.map((o) => [o.kind, o.line.key, o.line.label])).toEqual([
        ['spend', null, 'Untagged'],
      ]);
    });
  });

  describe('a suggested transfer that waits', () => {
    const waiting = (kind: 'expense' | 'income') =>
      summary({
        [kind]: group([
          {
            key: 'a',
            label: 'Groceries',
            count: 3,
            amount_paise: 300_000,
            pending_count: 1,
            pending_paise: 100_000,
          },
          { key: 'b', label: 'Food & Dining', count: 1, amount_paise: 100_000 },
        ]),
      });

    it('is a part of its own in amber, last, and the categories show what is left once it is taken out', () => {
      show('spend', waiting('expense'));
      expect(rows().map(cells)).toEqual([
        ['Groceries', '50.0%', '2', '₹2,000.00'],
        ['Food & Dining', '25.0%', '1', '₹1,000.00'],
        ['Possible transfer waiting', '25.0%', '1', '₹1,000.00'],
      ]);
      const drawn = [...arcs()] as SVGElement[];
      expect(drawn.length).toBe(3);
      expect(drawn[2].style.stroke).toBe('var(--ft-warn)');
      expect(flat(root().querySelector('.ring .mid'))).toBe('₹4,000spends · 4 rows');
      expect(root().querySelector('.ring')?.getAttribute('aria-label')).toContain(
        'Possible transfer ₹1,000.00',
      );
    });

    it('is on the income side too, and opens the Transfers page rather than rows of a category', () => {
      show('income', waiting('income'));
      expect(rows().map(cells)[2][0]).toBe('Possible transfer waiting');
      [...root().querySelectorAll<HTMLButtonElement>('tbody button')]
        .find((b) => b.textContent?.includes('Possible transfer'))!
        .click();
      expect(waitingOpened).toBe(1);
      expect(opened).toEqual([]);
    });

    it('leaves room for it in the ring: four categories, then Other', () => {
      const lines = ['A', 'B', 'C', 'D', 'E'].map((k, i) => ({
        key: k,
        label: k,
        count: 1,
        amount_paise: 500_000 - i * 10_000,
        pending_count: i === 0 ? 1 : 0,
        pending_paise: i === 0 ? 100_000 : 0,
      }));
      show('spend', summary({ expense: group(lines) }));
      expect(rows().map((r) => cells(r)[0].replace(' waiting', ''))).toEqual([
        'B',
        'C',
        'D',
        'E',
        'Other (1)▾',
        'Possible transfer',
      ]);
      expect(arcs().length).toBe(6);
    });

    it('is not shown for money put into investments, which is by payee, nor when nothing waits', () => {
      show('invest');
      expect(root().textContent).not.toContain('Possible transfer');
      show('spend');
      expect(root().textContent).not.toContain('Possible transfer');
    });
  });

  describe('income', () => {
    it('lists the sources, a refund among them', () => {
      show('income');
      expect(rows().map(cells)).toEqual([
        ['Salary', '98.9%', '1', '₹90,000.00'],
        ['Refund', '1.1%', '1', '₹1,000.00'],
      ]);
      expect(flat(root().querySelector('.ring .mid'))).toBe('₹91,000income · 2 rows');
    });
  });

  describe('invested', () => {
    it('lists the payees, and one with no payee as such', () => {
      show(
        'invest',
        summary({
          investment: {
            invested: investedGroup(
              [line('investments', 'Investments', 3, 3_000_000)],
              [
                { party_id: 7, name: 'Test Fund One', count: 2, amount_paise: 2_000_000 },
                { party_id: null, name: null, count: 1, amount_paise: 1_000_000 },
              ],
            ),
            redeemed: group(),
          },
        }),
      );
      expect(rows().map(cells)).toEqual([
        ['Test Fund One', '66.7%', '2', '₹20,000.00'],
        ['No payee', '33.3%', '1', '₹10,000.00'],
      ]);
      expect(flat(root().querySelector('.ring .mid'))).toBe('₹30,000invested · 3 rows');
    });

    it('opens a payee by its name, and a row with no payee as that', () => {
      show('invest');
      root().querySelector<HTMLButtonElement>('tbody tr button')!.click();
      expect(opened[0]).toMatchObject({
        kind: 'invest',
        line: { label: 'Test Fund One', key: '7' },
      });
    });
  });

  describe('many lines', () => {
    const many = () =>
      summary({
        expense: group([
          line('a', 'A', 1, 700_000),
          line('b', 'B', 1, 600_000),
          line('c', 'C', 1, 500_000),
          line('d', 'D', 1, 400_000),
          line('e', 'E', 1, 300_000),
          line('f', 'F', 2, 200_000),
          line('g', 'G', 3, 100_000),
        ]),
      });

    it('groups all after the fifth as Other, with a part of the ring and a button that opens it', () => {
      show('spend', many());
      expect(arcs().length).toBe(6);
      const last = rows()[5];
      expect(cells(last)).toEqual(['Other (2)▾', '10.7%', '5', '₹3,000.00']);
      expect(last.querySelector('button')!.getAttribute('aria-expanded')).toBe('false');
      expect(root().querySelector('.more-row')).toBeNull();
    });

    it('lists the lines in the place of Other when it is pressed, and groups them again on the fold row', () => {
      show('spend', many());
      rows()[5].querySelector<HTMLButtonElement>('button')!.click();
      fixture.detectChanges();
      expect(rows().map((r) => flat(r.querySelector('td')))).toEqual([
        'A',
        'B',
        'C',
        'D',
        'E',
        'F',
        'G',
      ]);
      expect(root().querySelector('tbody .other')).toBeNull();
      expect(arcs().length).toBe(6); // the ring keeps its five parts and Other
      const fold = root().querySelector<HTMLButtonElement>('tr.fold button')!;
      expect(flat(fold)).toBe('Group the small ones▴');
      fold.click();
      fixture.detectChanges();
      expect(rows().length).toBe(6);
      expect(root().querySelector('tr.fold')).toBeNull();
    });

    it('opens the rows of a line listed in the place of Other, and a press on the Other row opens the list', () => {
      show('spend', many());
      (rows()[5] as HTMLElement).click();
      fixture.detectChanges();
      rows()[5].querySelector<HTMLButtonElement>('button')!.click();
      expect(opened[0]).toMatchObject({ kind: 'spend', line: { label: 'F' } });
      expect(rows().length).toBe(7);
    });

    it('has no Other to open when there are five lines or fewer', () => {
      show('spend');
      expect(root().querySelector('tbody .other')).toBeNull();
    });
  });

  describe('nothing in the range', () => {
    it('says so, with an empty ring', () => {
      show('spend', summary({ expense: group() }));
      expect(flat(root().querySelector('tbody'))).toBe('No spends in this range.');
      expect(arcs().length).toBe(0);
      expect(flat(root().querySelector('.ring .mid'))).toBe('₹0spends · 0 rows');
    });
  });
});
