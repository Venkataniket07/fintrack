import { ComponentFixture, TestBed } from '@angular/core/testing';
import { vi } from 'vitest';
import { ReportSummary } from '../../models/report';
import { flat } from '../../testing/dialog-helpers';
import { group, investedGroup, summary } from '../../testing/report-fixture';
import { DashKpis } from './dash-kpis';

describe('DashKpis (the three figures and where the income went)', () => {
  let fixture: ComponentFixture<DashKpis>;

  function show(
    now: ReportSummary = summary(),
    before: ReportSummary | null = null,
    label = 'Sep',
  ) {
    fixture = TestBed.createComponent(DashKpis);
    fixture.componentRef.setInput('summary', now);
    fixture.componentRef.setInput('previous', before);
    fixture.componentRef.setInput('previousLabel', label);
    fixture.detectChanges();
  }

  const root = () => fixture.nativeElement as HTMLElement;
  const tabs = () => [...root().querySelectorAll<HTMLButtonElement>('[role="tab"]')];
  const figure = (i: number) => flat(tabs()[i].querySelector('.kv'));
  const change = (i: number) => flat(tabs()[i].querySelector('.kd'));

  it('is a list of three tabs, Spends first and chosen', () => {
    show();
    expect(root().querySelector('[role="tablist"]')?.getAttribute('aria-label')).toBe(
      'What to show below',
    );
    expect(tabs().map((t) => flat(t.querySelector('.kl')))).toEqual([
      'Spends',
      'Income',
      'Invested',
    ]);
    expect(tabs().map((t) => t.getAttribute('aria-selected'))).toEqual(['true', 'false', 'false']);
    expect(fixture.componentInstance.kind()).toBe('spend');
  });

  it('shows what was spent, what came in and what was put into investments', () => {
    show();
    expect([0, 1, 2].map(figure)).toEqual(['₹5,000', '₹91,000', '₹20,000']);
  });

  it('shows no change when the earlier period is not known', () => {
    show();
    expect([0, 1, 2].map(change)).toEqual(['', '', '']);
  });

  describe('against the earlier period', () => {
    const before = (over: Partial<ReportSummary>) => summary({ date_from: '2026-09-01', ...over });

    it('says more spends is not good and more income is', () => {
      show(
        summary(),
        before({
          expense: group([
            { key: 'groceries', label: 'Groceries', count: 1, amount_paise: 400000 },
          ]),
          income: group([{ key: 'salary', label: 'Salary', count: 1, amount_paise: 8000000 }]),
        }),
      );
      expect(change(0)).toBe('▲ +₹1,000.00 vs Sep');
      expect(tabs()[0].querySelector('.kd .bad')).not.toBeNull();
      expect(change(1)).toBe('▲ +₹11,000.00 vs Sep');
      expect(tabs()[1].querySelector('.kd .good')).not.toBeNull();
    });

    it('says less spends is good and less invested is not', () => {
      show(
        summary(),
        before({
          expense: group([
            { key: 'groceries', label: 'Groceries', count: 1, amount_paise: 600000 },
          ]),
          investment: {
            invested: investedGroup([
              { key: 'investments', label: 'Investments', count: 1, amount_paise: 2500000 },
            ]),
            redeemed: group(),
          },
        }),
      );
      expect(change(0)).toBe('▼ −₹1,000.00 vs Sep');
      expect(tabs()[0].querySelector('.kd .good')).not.toBeNull();
      expect(change(2)).toBe('▼ −₹5,000.00 vs Sep');
      expect(tabs()[2].querySelector('.kd .bad')).not.toBeNull();
    });

    it('points up for a rise and down for a fall, whatever the colour, and hides the arrow from a screen reader', () => {
      show(
        summary(),
        before({
          expense: group([
            { key: 'groceries', label: 'Groceries', count: 1, amount_paise: 600000 },
          ]),
          income: group([{ key: 'salary', label: 'Salary', count: 1, amount_paise: 8000000 }]),
        }),
      );
      const arrow = (i: number) => tabs()[i].querySelector('.kd .arrow');
      expect(arrow(0)?.textContent).toBe('▼');
      expect(tabs()[0].querySelector('.kd .good')).not.toBeNull();
      expect(arrow(1)?.textContent).toBe('▲');
      expect(arrow(0)?.getAttribute('aria-hidden')).toBe('true');
    });

    it('says the same when nothing changed, and a dash when both periods are empty', () => {
      show(summary(), before({}));
      expect(change(0)).toBe('Same as Sep');
      TestBed.resetTestingModule();
      show(
        summary({ investment: { invested: investedGroup(), redeemed: group() } }),
        before({ investment: { invested: investedGroup(), redeemed: group() } }),
      );
      expect(change(2)).toBe('—');
    });
  });

  describe('choosing a figure', () => {
    it('makes it the chosen tab, with one stop for the keyboard', () => {
      show();
      tabs()[1].click();
      fixture.detectChanges();
      expect(fixture.componentInstance.kind()).toBe('income');
      expect(tabs().map((t) => t.getAttribute('aria-selected'))).toEqual([
        'false',
        'true',
        'false',
      ]);
      expect(tabs().map((t) => t.getAttribute('tabindex'))).toEqual(['-1', '0', '-1']);
    });

    it('moves between the tabs with the arrow keys, round the ends', () => {
      show();
      tabs()[0].dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }));
      fixture.detectChanges();
      expect(fixture.componentInstance.kind()).toBe('income');
      tabs()[1].dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true }));
      tabs()[0].dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true }));
      fixture.detectChanges();
      expect(fixture.componentInstance.kind()).toBe('invest');
    });
  });

  describe('where the income went', () => {
    const split = () => root().querySelector('.split')!;

    it('says where the income went, with each part as a share of it', () => {
      show();
      expect(flat(split().querySelector('h2'))).toBe('Where your income of ₹91,000.00 went');
      expect([...split().querySelectorAll('.skey span')].map((s) => flat(s))).toEqual([
        'Spends ₹5,000 · 5.5%',
        'Invested ₹20,000 · 22.0%',
        'Left over ₹66,000 · 72.5%',
      ]);
    });

    it('draws the bar as three parts sized by their amounts, and says them in words', () => {
      show();
      const bar = split().querySelector('.sbar')!;
      expect(bar.getAttribute('role')).toBe('img');
      expect(bar.getAttribute('aria-label')).toBe(
        'Spends ₹5,000, Invested ₹20,000, Left over ₹66,000',
      );
      expect([...bar.querySelectorAll('i')].map((i) => (i as HTMLElement).style.flexGrow)).toEqual([
        '500000',
        '2000000',
        '6600000',
      ]);
    });

    it('says when spends and investments were more than the income, and shares by what went out', () => {
      show(
        summary({
          income: group([{ key: 'salary', label: 'Salary', count: 1, amount_paise: 1000000 }]),
          expense: group([
            { key: 'groceries', label: 'Groceries', count: 1, amount_paise: 900000 },
          ]),
          investment: {
            invested: investedGroup([
              { key: 'investments', label: 'Investments', count: 1, amount_paise: 300000 },
            ]),
            redeemed: group(),
          },
        }),
      );
      expect(flat(split().querySelector('h2'))).toBe(
        'Spends and investments were ₹2,000.00 more than income',
      );
      expect([...split().querySelectorAll('.skey span')].map((s) => flat(s))[2]).toBe(
        'Over income ₹2,000 · 16.7%',
      );
    });

    it('says there is no income in the range, with no bar', () => {
      show(summary({ income: group() }));
      expect(split().querySelector('.sbar i')).toBeNull();
      expect(flat(split().querySelector('.skey'))).toBe('No income in this range.');
    });
  });

  describe('the underline', () => {
    afterEach(() => vi.unstubAllGlobals());

    it('is placed under the chosen tab again when the width changes', () => {
      let resized: () => void = () => undefined;
      vi.stubGlobal(
        'ResizeObserver',
        class {
          constructor(cb: () => void) {
            resized = cb;
          }
          observe() {}
          disconnect() {}
        },
      );
      const sizes = { offsetWidth: 120, offsetLeft: 40, offsetTop: 4, offsetHeight: 60 };
      for (const [k, v] of Object.entries(sizes))
        vi.spyOn(HTMLElement.prototype, k as 'offsetWidth', 'get').mockReturnValue(v);
      show();
      resized();
      fixture.detectChanges();
      const ink = root().querySelector<HTMLElement>('.tab-ink')!;
      expect(ink.style.width).toBe('98px'); // the tab's width less its own padding
      expect(ink.style.top).toBe('62px');
      expect(ink.style.transform).toBe('translateX(40px)');
      vi.restoreAllMocks();
    });
  });
});
