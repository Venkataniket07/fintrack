import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { ExcludedLine, ReportSummary } from '../../models/report';
import { flat } from '../../testing/dialog-helpers';
import { group, investedGroup, summary } from '../../testing/report-fixture';
import { DashLeftOut } from './dash-left-out';

describe('DashLeftOut (what is left out, and what waits for you)', () => {
  let fixture: ComponentFixture<DashLeftOut>;
  let excluded: ExcludedLine[];
  let untagged: number;

  beforeEach(() => TestBed.configureTestingModule({ providers: [provideRouter([])] }));

  function show(s: ReportSummary = summary()) {
    excluded = [];
    untagged = 0;
    fixture = TestBed.createComponent(DashLeftOut);
    fixture.componentRef.setInput('summary', s);
    fixture.componentInstance.openExcluded.subscribe((l) => excluded.push(l));
    fixture.componentInstance.openUntagged.subscribe(() => untagged++);
    fixture.detectChanges();
  }

  const root = () => fixture.nativeElement as HTMLElement;
  const items = () => [...root().querySelectorAll('.line-item')].map((i) => flat(i));
  const button = (label: string) =>
    [...root().querySelectorAll<HTMLButtonElement>('button')].find((b) => b.textContent?.trim() === label);

  const transfer = (over: Partial<ExcludedLine> = {}): ExcludedLine => ({
    reason: 'confirmed_transfer',
    key: null,
    label: 'Confirmed transfers',
    count: 2,
    debit_paise: 250_000,
    credit_paise: 250_000,
    ...over,
  });

  it('is named for what it holds', () => {
    show();
    expect(flat(root().querySelector('h2'))).toBe('Left out, or waiting for you');
  });

  describe('moved between your own accounts', () => {
    it('shows the amount that moved, and says it is left out', () => {
      show();
      expect(items()[0]).toBe(
        'Moved between your own accounts₹2,500.002 confirmed transfer rows. Left out of spends and income.',
      );
    });

    it('says one row in the singular, and none when there are none', () => {
      show(summary({ excluded: { count: 1, debit_paise: 100, credit_paise: 0, lines: [transfer({ count: 1, debit_paise: 100, credit_paise: 0 })] } }));
      expect(items()[0]).toContain('1 confirmed transfer row. Left out');
      show(summary({ excluded: { count: 0, debit_paise: 0, credit_paise: 0, lines: [] } }));
      expect(items()[0]).toBe('Moved between your own accounts₹0.00None confirmed in this range.');
    });

    it('opens its rows by its name', () => {
      show();
      button('Moved between your own accounts')!.click();
      expect(excluded).toEqual([transfer()]);
    });
  });

  describe('suggested transfers', () => {
    it('says none wait, with a dash of an amount', () => {
      show();
      expect(items()[1]).toBe('Possible transfers waiting₹0.00Nothing waiting in this range.');
    });

    it('counts them, with the amount, and says they still count', () => {
      show(summary({ pending: { count: 2, amount_paise: 450_000 } }));
      expect(items()[1]).toBe(
        'Possible transfers waiting₹4,500.002 suggested transfers. Counted in spends and income until you decide.',
      );
      show(summary({ pending: { count: 1, amount_paise: 100 } }));
      expect(items()[1]).toContain('1 suggested transfer. Counted');
    });

    it('links to the suggestions only when there are some', () => {
      show();
      expect(root().querySelector('a[href="/transfers?status=suggested"]')).toBeNull();
      expect(button('Review transfers')?.disabled).toBe(true);
      show(summary({ pending: { count: 1, amount_paise: 100 } }));
      expect(root().querySelector('a[href="/transfers?status=suggested"]')?.textContent?.trim()).toBe('Review transfers');
    });
  });

  describe('untagged spends', () => {
    it('shows the rows with no category, still in spends but in no category total', () => {
      show();
      expect(items()[2]).toBe(
        'Untagged spends waiting₹1,000.002 rows. In spends, but not in any category total.',
      );
    });

    it('leaves out the rows of a suggested transfer, which are listed on their own line above', () => {
      show(
        summary({
          expense: group([
            { key: null, label: 'Untagged', count: 3, amount_paise: 500_000, pending_count: 1, pending_paise: 300_000 },
          ]),
        }),
      );
      expect(items()[2]).toBe(
        'Untagged spends waiting₹2,000.002 rows. In spends, but not in any category total.',
      );
    });

    it('says every spend has a category when none is untagged', () => {
      show(summary({ expense: group([{ key: 'groceries', label: 'Groceries', count: 1, amount_paise: 100 }]) }));
      expect(items()[2]).toBe('Untagged spends waiting₹0.00Every spend has a category.');
      expect(button('Set categories')?.disabled).toBe(true);
    });

    it('opens the untagged rows to set their categories', () => {
      show();
      button('Set categories')!.click();
      expect(untagged).toBe(1);
    });
  });

  describe('a category marked as not spending', () => {
    const marked = (): ExcludedLine => ({
      reason: 'category',
      key: 'self_transfer',
      label: 'Self transfer',
      count: 3,
      debit_paise: 300_000,
      credit_paise: 0,
    });

    it('is a line of its own, by its label, with its rows opening', () => {
      show(summary({ excluded: { count: 5, debit_paise: 550_000, credit_paise: 250_000, lines: [transfer(), marked()] } }));
      expect(items()[3]).toBe('Self transfer₹3,000.003 rows. Left out of spends and income.');
      button('Self transfer')!.click();
      expect(excluded).toEqual([marked()]);
    });

    it('says both sides when it has debits and credits', () => {
      show(summary({ excluded: { count: 4, debit_paise: 300_000, credit_paise: 100_000, lines: [{ ...marked(), count: 4, credit_paise: 100_000 }] } }));
      expect(items().find((i) => i.startsWith('Self transfer'))).toContain('4 rows · debit ₹3,000.00 · credit ₹1,000.00. Left out');
    });
  });

  describe('a category that is no longer in the category file', () => {
    const gone = (over: Partial<ExcludedLine> = {}): ExcludedLine => ({
      reason: 'unknown_category',
      key: 'old_cash',
      label: 'old_cash',
      count: 2,
      debit_paise: 150_000,
      credit_paise: 0,
      ...over,
    });

    it('is flagged as waiting, by its key, and says it is in no total', () => {
      show(summary({ unknown_category: [gone()] }));
      expect(items()[3]).toBe('Unknown category: old_cash waiting₹1,500.002 rows. In no total: this category is not in the category file.');
    });

    it('opens the rows behind it', () => {
      show(summary({ unknown_category: [gone()] }));
      button('Unknown category: old_cash')!.click();
      expect(excluded).toEqual([gone()]);
    });

    it('says both sides when it has debits and credits', () => {
      show(summary({ unknown_category: [gone({ credit_paise: 40_000 })] }));
      expect(items()[3]).toContain('2 rows · debit ₹1,500.00 · credit ₹400.00. In no total');
    });

    it('is not listed when every category is known', () => {
      show();
      expect(items().some((i) => i.startsWith('Unknown category'))).toBe(false);
    });
  });

  describe('money taken out of investments', () => {
    it('is a line of its own that says it is not income, after the others', () => {
      show();
      expect(items().at(-1)).toBe('Taken out of investments₹5,000.001 row. Not counted as income.');
    });

    it('is not listed when nothing was taken out', () => {
      show(summary({ investment: { invested: investedGroup(), redeemed: group() } }));
      expect(items().some((i) => i.startsWith('Taken out of investments'))).toBe(false);
    });
  });
});
