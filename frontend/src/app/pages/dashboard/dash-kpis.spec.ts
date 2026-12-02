import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ReportSummary } from '../../models/report';
import { flat } from '../../testing/dialog-helpers';
import { group, investedGroup, summary } from '../../testing/report-fixture';
import { Comparison } from './dash-math';
import { DashKpis } from './dash-kpis';

const CLEAN: Comparison = { kind: 'clean', note: '' };

describe('DashKpis (income, invested, left over and where the income went)', () => {
  let fixture: ComponentFixture<DashKpis>;

  function show(
    now: ReportSummary = summary(),
    before: ReportSummary | null = null,
    comparison: Comparison | null = before ? CLEAN : null,
  ) {
    fixture = TestBed.createComponent(DashKpis);
    fixture.componentRef.setInput('summary', now);
    fixture.componentRef.setInput('previous', before);
    fixture.componentRef.setInput('previousLabel', 'Sep');
    fixture.componentRef.setInput('comparison', comparison);
    fixture.detectChanges();
  }

  const root = () => fixture.nativeElement as HTMLElement;
  const cols = () => [...root().querySelectorAll<HTMLElement>('.col')];
  const figure = (i: number) => flat(cols()[i].querySelector('.kv'));
  const change = (i: number) => flat(cols()[i].querySelector('.kd'));
  const split = () => root().querySelector('.split')!;
  const keys = () => [...split().querySelectorAll('.skey span')].map((s) => flat(s));

  const income = (paise: number) =>
    group([{ key: 'salary', label: 'Salary', count: 1, amount_paise: paise }]);
  const spend = (paise: number) =>
    group([{ key: 'groceries', label: 'Groceries', count: 1, amount_paise: paise }]);
  const invested = (paise: number) => ({
    invested: investedGroup([{ key: 'investments', label: 'Investments', count: 1, amount_paise: paise }]),
    redeemed: group(),
  });
  const before = (over: Partial<ReportSummary>) => summary({ date_from: '2026-09-01', ...over });

  it('shows income, what was put into investments and what was left over', () => {
    show();
    expect(cols().map((c) => flat(c.querySelector('.kl')))).toEqual(['Income', 'Invested', 'Left over']);
    expect([0, 1, 2].map(figure)).toEqual(['₹91,000', '₹20,000', '₹66,000']);
  });

  it('shows no change when the earlier period is not known', () => {
    show();
    expect([0, 1, 2].map(change)).toEqual(['', '', '']);
  });

  describe('against the earlier period', () => {
    it('colours more income as good, and money put in as neither good nor bad', () => {
      show(
        summary(),
        before({
          income: income(8000000),
          investment: invested(2500000),
        }),
      );
      expect(change(0)).toBe('▲ +₹11,000.00 vs Sep');
      expect(cols()[0].querySelector('.kd .good')).not.toBeNull();
      expect(change(1)).toBe('▼ −₹5,000.00 vs Sep');
      expect(cols()[1].querySelector('.kd .good, .kd .bad')).toBeNull();
      expect(cols()[1].querySelector('.kd .neutral')).not.toBeNull();
    });

    it('points the arrow at the figure on show, and hides it from a screen reader', () => {
      show(summary(), before({ income: income(8000000) }));
      const arrow = cols()[0].querySelector('.kd .arrow')!;
      expect(arrow.textContent).toBe('▲');
      expect(arrow.getAttribute('aria-hidden')).toBe('true');
    });

    it('says the same when nothing changed, and a dash when both periods are empty', () => {
      show(summary(), before({}));
      expect(change(0)).toBe('Same as Sep');
      TestBed.resetTestingModule();
      show(
        summary({ investment: { invested: investedGroup(), redeemed: group() } }),
        before({ investment: { invested: investedGroup(), redeemed: group() } }),
      );
      expect(change(1)).toBe('—');
    });

    it('draws every change neutral and says why when the comparison is not like for like', () => {
      show(summary(), before({ income: income(8000000) }), {
        kind: 'qualified',
        note: 'Not like for like: 28 days against 31',
      });
      expect(change(0)).toBe('▲ +₹11,000.00 vs Sep');
      expect(root().querySelector('.kd .good, .kd .bad')).toBeNull();
      expect(flat(root().querySelector('[data-test="comparison-note"]'))).toBe(
        'Not like for like: 28 days against 31.',
      );
    });

    it('shows no change, only the reason, when the earlier period has no statements', () => {
      show(summary(), before({}), { kind: 'unavailable', note: 'No statements cover Sep, so there is nothing to compare with' });
      expect([0, 1, 2].map(change)).toEqual(['', '', '']);
      expect(root().querySelector('[data-test="comparison-note"]')).not.toBeNull();
    });
  });

  describe('where the income went: every share is of income', () => {
    it('says where the income went, each part as a share of it, and the parts add up to the income', () => {
      show();
      expect(flat(split().querySelector('h2'))).toBe('Where your income of ₹91,000.00 went');
      expect(keys()).toEqual(['Spends ₹5,000 · 5.5%', 'Invested ₹20,000 · 22.0%', 'Left over ₹66,000 · 72.5%']);
      const bar = split().querySelector('.sbar')!;
      expect(bar.getAttribute('role')).toBe('img');
      expect([...bar.querySelectorAll('i')].map((i) => (i as HTMLElement).style.flexGrow)).toEqual([
        '500000',
        '2000000',
        '6600000',
      ]);
      expect(500000 + 2000000 + 6600000).toBe(9100000);
    });

    describe('when spends and investments passed the income', () => {
      // Income 1,35,000, spends 1,29,500, invested 25,000.
      beforeEach(() =>
        show(summary({ income: income(13500000), expense: spend(12950000), investment: invested(2500000) })),
      );

      it('shows spends and invested as shares of income, not of what went out', () => {
        expect(keys().slice(0, 2)).toEqual(['Spends ₹1,29,500 · 95.9%', 'Invested ₹25,000 · 18.5%']);
      });

      it('says how much of the income went out in total and the deficit, with no third part', () => {
        expect(keys()).toHaveLength(3);
        expect(flat(split().querySelector('[data-test="over-income"]'))).toBe(
          '114.4% of income went out · ₹19,500 over',
        );
        expect(flat(split().querySelector('h2'))).toBe('Spends and investments were ₹19,500.00 more than income');
        expect(split().textContent).not.toContain('Left over');
      });

      it('draws the excess as the part of the bar past the income line, not as a segment of its own', () => {
        const bar = split().querySelector('.sbar')!;
        const segments = [...bar.querySelectorAll('i:not(.excess)')];
        expect(segments.map((i) => (i as HTMLElement).style.flexGrow)).toEqual(['12950000', '2500000']);
        expect((bar.querySelector('.line') as HTMLElement).style.left).toBe('87.38%');
        expect((bar.querySelector('.excess') as HTMLElement).style.left).toBe('87.38%');
      });

      it('says it in the tile as an absolute deficit', () => {
        expect(cols()[2].querySelector('.kl')?.textContent).toContain('Over income');
        expect(figure(2)).toBe('₹19,500');
      });
    });

    it('shows the absolute deficit and no shares when there is no income', () => {
      show(summary({ income: group(), expense: spend(1240000), investment: { invested: investedGroup(), redeemed: group() } }));
      expect(cols()[2].querySelector('.kl')?.textContent).toContain('Over income');
      expect(figure(2)).toBe('₹12,400');
      const text = flat(split().querySelector('[data-test="no-income"]'));
      expect(text).toContain('No income in this range, so shares of income are not available.');
      expect(text).toContain('Spends ₹12,400');
      expect(text).not.toContain('%');
      expect(split().querySelector('.sbar')).toBeNull();
    });

    it('says so when nothing at all was recorded', () => {
      show(summary({ income: group(), expense: group(), investment: { invested: investedGroup(), redeemed: group() } }));
      expect(flat(split().querySelector('.skey'))).toBe('Nothing was spent, invested or received in this range.');
    });

    it('gives each figure a row on a wide card too when one is 12 characters or more, and not otherwise', () => {
      show(summary({ income: income(19999999) })); // ₹1,99,999.99
      expect(fixture.nativeElement.classList.contains('stack')).toBe(true);
      show();
      expect(fixture.nativeElement.classList.contains('stack')).toBe(false);
    });

    it('stacks a figure of 13 characters or more under its name', () => {
      show(summary({ income: income(98765432100000) }));
      expect(cols()[0].classList.contains('long')).toBe(true);
      expect(cols()[1].classList.contains('long')).toBe(false);
    });
  });

  describe('the left over tile against the earlier period', () => {
    it('follows the signed figure: going from left over to over income is bad, and the arrow points down', () => {
      show(
        summary({ income: income(1000000), expense: spend(1200000), investment: invested(0) }),
        before({ income: income(3000000), expense: spend(1000000), investment: invested(0) }),
      );
      expect(figure(2)).toBe('₹2,000');
      expect(change(2)).toBe('▼ −₹22,000.00 vs Sep');
      expect(cols()[2].querySelector('.kd .bad')).not.toBeNull();
    });

    it('says a deficit that grew went up in the figure on show and is bad', () => {
      show(
        summary({ income: income(1000000), expense: spend(1500000), investment: invested(0) }),
        before({ income: income(1000000), expense: spend(1200000), investment: invested(0) }),
      );
      expect(cols()[2].querySelector('.kd .arrow')?.textContent).toBe('▲');
      expect(cols()[2].querySelector('.kd .bad')).not.toBeNull();
    });
  });
});
