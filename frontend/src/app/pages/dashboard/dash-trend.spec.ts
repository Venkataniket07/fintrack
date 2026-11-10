import { ComponentFixture, TestBed } from '@angular/core/testing';
import { vi } from 'vitest';
import { MonthTotals } from '../../models/report';
import { LoadState } from '../../accounts.service';
import { flat } from '../../testing/dialog-helpers';
import { Kind } from './dash-kpis';
import { DashTrend } from './dash-trend';

const month = (m: string, from: string, to: string, spend: number, income = 0, invested = 0): MonthTotals => ({
  month: m,
  date_from: from,
  date_to: to,
  spend_paise: spend,
  spend_count: spend ? 1 : 0,
  income_paise: income,
  income_count: income ? 1 : 0,
  invested_paise: invested,
  invested_count: invested ? 1 : 0,
});

// Three whole months before, and the range itself: 1 to 26 October.
const SERIES = {
  before: [
    month('2026-07', '2026-07-01', '2026-07-31', 100_000, 900_000, 50_000),
    month('2026-08', '2026-08-01', '2026-08-31', 300_000, 800_000, 70_000),
    month('2026-09', '2026-09-01', '2026-09-30', 200_000, 700_000, 60_000),
  ],
  within: [month('2026-10', '2026-10-01', '2026-10-26', 150_000, 600_000, 90_000)],
};

describe('DashTrend (the months chart)', () => {
  let fixture: ComponentFixture<DashTrend>;
  let retried: number;

  function show(kind: Kind = 'spend', series: typeof SERIES | null = SERIES, state: LoadState = 'ready') {
    retried = 0;
    fixture = TestBed.createComponent(DashTrend);
    fixture.componentRef.setInput('kind', kind);
    fixture.componentRef.setInput('series', series);
    fixture.componentRef.setInput('state', state);
    fixture.componentInstance.retry.subscribe(() => retried++);
    fixture.detectChanges();
  }

  const root = () => fixture.nativeElement as HTMLElement;
  const bars = () => [...root().querySelectorAll<SVGRectElement>('.chart rect.bar')];

  it('is named by the chosen figure', () => {
    show('spend');
    expect(flat(root().querySelector('h2'))).toBe('Spends by month');
    show('income');
    expect(flat(root().querySelector('h2'))).toBe('Income by month');
    show('invest');
    expect(flat(root().querySelector('h2'))).toBe('Investments by month');
  });

  it('draws a bar for each month, those of the range bright, the months before grey, a part month lighter', () => {
    show('spend');
    expect(bars().length).toBe(4);
    expect(bars().map((b) => b.classList.contains('on'))).toEqual([false, false, false, true]);
    expect(bars().map((b) => b.classList.contains('part'))).toEqual([false, false, false, true]);
    expect(flat(root().querySelector('.meta'))).toBe('Highlighted: your range · grey: months before · lighter: part of a month');
  });

  it('makes the tallest bar the month with the most', () => {
    show('spend');
    const h = bars().map((b) => Number(b.getAttribute('height')));
    expect(h[1]).toBe(Math.max(...h)); // August, ₹3,000.00
    expect(h[0]).toBeLessThan(h[2]);
  });

  it('says the highest and lowest months, the part month so far, and the average of the full ones', () => {
    show('spend');
    expect(flat(root().querySelector('.summary'))).toBe(
      'Spends were highest in Aug 2026 (₹3,000.00) and lowest in Jul 2026 (₹1,000.00). 1–26 Oct: ₹1,500.00. ' +
        'The dashed line is the average of the full months, ₹2,000.00.',
    );
    expect(root().querySelector('.chart line.avg')).not.toBeNull();
  });

  it('describes the chart in words for a screen reader', () => {
    show('spend');
    expect(root().querySelector('.chart svg')?.getAttribute('aria-label')).toBe(
      '4 bars from Jul to Oct; highest ₹3,000.00',
    );
  });

  it('follows the chosen figure', () => {
    show('income');
    expect(flat(root().querySelector('.summary'))).toContain('Income was highest in Jul 2026 (₹9,000.00)');
    expect(bars().length).toBe(4);
  });

  it('has a table of the same numbers, closed to begin with', () => {
    show('spend');
    const details = root().querySelector('details.tbl') as HTMLDetailsElement;
    expect(details.open).toBe(false);
    expect([...root().querySelectorAll('thead th')].map((th) => flat(th))).toEqual(['Month', 'Spends', 'Income', 'Invested']);
    expect([...root().querySelectorAll('tbody tr')].map((r) => [...r.children].map((c) => flat(c)))).toEqual([
      ['Jul 2026 · before', '₹1,000.00', '₹9,000.00', '₹500.00'],
      ['Aug 2026 · before', '₹3,000.00', '₹8,000.00', '₹700.00'],
      ['Sep 2026 · before', '₹2,000.00', '₹7,000.00', '₹600.00'],
      ['Oct 2026 (1–26)', '₹1,500.00', '₹6,000.00', '₹900.00'],
    ]);
  });

  it('has no average line when no month is whole', () => {
    show('spend', { before: [], within: [month('2026-10', '2026-10-01', '2026-10-04', 5_000)] });
    expect(root().querySelector('.chart line.avg')).toBeNull();
    expect(flat(root().querySelector('.summary'))).not.toContain('dashed line');
  });

  it('says only Your range when the range holds every month', () => {
    show('spend', { before: [], within: [month('2026-09', '2026-09-01', '2026-09-30', 1_000), month('2026-10', '2026-10-01', '2026-10-31', 2_000)] });
    expect(flat(root().querySelector('.meta'))).toBe('Your range');
  });

  it('says it is loading, and has no bars', () => {
    show('spend', null, 'loading');
    expect(root().querySelector('[role="status"]')?.textContent).toContain('Loading the months');
    expect(bars().length).toBe(0);
  });

  it('says it could not load, with a retry that asks again', () => {
    show('spend', null, 'error');
    expect(root().querySelector('[role="alert"]')?.textContent).toContain('Could not load the months');
    [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === 'Retry')!.click();
    expect(retried).toBe(1);
  });

  it('is drawn to the width it has, watches for a resize, and stops watching when it goes', () => {
    const watched: string[] = [];
    let resized: () => void = () => undefined;
    vi.stubGlobal(
      'ResizeObserver',
      class {
        constructor(cb: () => void) {
          resized = cb;
        }
        observe() {
          watched.push('observe');
        }
        disconnect() {
          watched.push('disconnect');
        }
      },
    );
    try {
      show('spend');
      expect(watched).toEqual(['observe']);
      resized();
      fixture.destroy();
      expect(watched).toEqual(['observe', 'disconnect']);
    } finally {
      vi.unstubAllGlobals();
    }
  });
});
