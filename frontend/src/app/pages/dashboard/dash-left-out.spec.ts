import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ExcludedLine, ReportSummary } from '../../models/report';
import { flat } from '../../testing/dialog-helpers';
import { group, investedGroup, summary } from '../../testing/report-fixture';
import { DashLeftOut } from './dash-left-out';

describe('DashLeftOut (what the totals leave out)', () => {
  let fixture: ComponentFixture<DashLeftOut>;
  let excluded: ExcludedLine[];

  function show(s: ReportSummary = summary(), filtered = false) {
    excluded = [];
    fixture = TestBed.createComponent(DashLeftOut);
    fixture.componentRef.setInput('summary', s);
    fixture.componentRef.setInput('filtered', filtered);
    fixture.componentInstance.openExcluded.subscribe((l) => excluded.push(l));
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

  const marked = (): ExcludedLine => ({
    reason: 'category',
    key: 'self_transfer',
    label: 'Self transfer',
    count: 3,
    debit_paise: 300_000,
    credit_paise: 0,
  });

  it('is named for what it holds', () => {
    show();
    expect(flat(root().querySelector('h2'))).toBe('Left out of these totals');
  });

  describe('confirmed transfers', () => {
    it('shows the amount that moved, and says it is left out', () => {
      show();
      expect(items()[0]).toBe(
        'Confirmed transfers2 rows of money moved between your own accounts. Left out of spends and income.₹2,500.00',
      );
    });

    it('says one row in the singular, and none when there are none', () => {
      show(summary({ excluded: { count: 1, debit_paise: 100, credit_paise: 0, lines: [transfer({ count: 1, debit_paise: 100, credit_paise: 0 })] } }));
      expect(items()[0]).toContain('1 row of money moved');
      show(summary({ excluded: { count: 0, debit_paise: 0, credit_paise: 0, lines: [] } }));
      expect(items()[0]).toBe('Confirmed transfersNone confirmed in this range.₹0.00');
    });

    it('says it has only the side in this account when the page is narrowed to one account', () => {
      show(summary(), true);
      expect(items()[0]).toContain('the side in this account only');
      show(summary(), false);
      expect(items()[0]).not.toContain('only');
    });

    it('opens its rows by its name', () => {
      show();
      button('Confirmed transfers')!.click();
      expect(excluded).toEqual([transfer()]);
    });
  });

  describe('a category marked as not spending', () => {
    it('is a line of its own, by its label, with its rows opening', () => {
      show(summary({ excluded: { count: 5, debit_paise: 550_000, credit_paise: 250_000, lines: [transfer(), marked()] } }));
      expect(items()[1]).toBe('Self transfer3 rows. Left out of spends and income.₹3,000.00');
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
      expect(items()[1]).toBe('Unknown category: old_cash waiting2 rows. In no total: this category is not in the category file.₹1,500.00');
    });

    it('opens the rows behind it', () => {
      show(summary({ unknown_category: [gone()] }));
      button('Unknown category: old_cash')!.click();
      expect(excluded).toEqual([gone()]);
    });

    it('is not listed when every category is known', () => {
      show();
      expect(items().some((i) => i.startsWith('Unknown category'))).toBe(false);
    });
  });

  describe('money taken out of investments', () => {
    it('is a line of its own that says it is not income, after the others', () => {
      show();
      expect(items().at(-1)).toBe('Taken out of investments1 row. Not counted as income.₹5,000.00');
    });

    it('is not listed when nothing was taken out', () => {
      show(summary({ investment: { invested: investedGroup(), redeemed: group() } }));
      expect(items().some((i) => i.startsWith('Taken out of investments'))).toBe(false);
    });
  });

  describe('the one line a folded card shows', () => {
    it('counts the lines and the money they hold, debits and credits not netted', () => {
      show(summary({ excluded: { count: 5, debit_paise: 550_000, credit_paise: 250_000, lines: [transfer(), marked()] } }));
      // 2,500 confirmed transfers, 3,000 self transfer, 5,000 taken out of investments
      expect(flat(root().querySelector('.disc'))).toBe('3 lines · ₹10,500 not counted');
    });

    it('adds both sides of a category line, and one side of a confirmed transfer', () => {
      const lines = [transfer(), { ...marked(), debit_paise: 300_000, credit_paise: 100_000 }];
      const unknown = { ...marked(), key: 'old', label: 'Old', debit_paise: 50_000, credit_paise: 20_000 };
      show(summary({ excluded: { count: 5, debit_paise: 550_000, credit_paise: 350_000, lines }, unknown_category: [unknown] }));
      // 2,500 confirmed transfers, 3,000 + 1,000 self transfer, 500 + 200 unknown, 5,000 taken out of investments
      expect(flat(root().querySelector('.disc'))).toBe('4 lines · ₹12,200 not counted');
    });

    it('is closed until it is pressed, and says so for a screen reader', () => {
      show();
      const disc = root().querySelector<HTMLButtonElement>('.disc')!;
      expect(disc.getAttribute('aria-expanded')).toBe('false');
      expect(root().querySelector('.fill')?.classList.contains('shut')).toBe(true);
      disc.click();
      fixture.detectChanges();
      expect(disc.getAttribute('aria-expanded')).toBe('true');
      expect(root().querySelector('.fill')?.classList.contains('shut')).toBe(false);
    });

    it('says nothing is left out when nothing is', () => {
      show(summary({ excluded: { count: 0, debit_paise: 0, credit_paise: 0, lines: [] }, investment: { invested: investedGroup(), redeemed: group() } }));
      expect(flat(root().querySelector('.disc'))).toBe('Nothing left out');
    });
  });

  it('is built from a summary whose excluded totals are the sum of its lines', () => {
    const s = summary({ excluded: { count: 5, debit_paise: 550_000, credit_paise: 250_000, lines: [transfer(), marked()] } });
    const sum = (k: 'count' | 'debit_paise' | 'credit_paise') => s.excluded.lines.reduce((t, l) => t + l[k], 0);
    expect([sum('count'), sum('debit_paise'), sum('credit_paise')]).toEqual([s.excluded.count, s.excluded.debit_paise, s.excluded.credit_paise]);
  });
});
