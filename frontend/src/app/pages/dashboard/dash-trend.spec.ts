import { ComponentFixture, TestBed } from '@angular/core/testing';
import { vi } from 'vitest';
import { MonthTotals } from '../../models/report';
import { LoadState } from '../../load-state';
import { flat } from '../../testing/dialog-helpers';
import { Kind } from './dash-kpis';
import { DashTrend } from './dash-trend';

const month = (
  m: string,
  from: string,
  to: string,
  spend: number,
  income = 0,
  invested = 0,
  coverage: MonthTotals['coverage'] = 'full',
  covered?: number,
): MonthTotals => ({
  month: m,
  date_from: from,
  date_to: to,
  spend_paise: spend,
  spend_count: spend ? 1 : 0,
  income_paise: income,
  income_count: income ? 1 : 0,
  invested_paise: invested,
  invested_count: invested ? 1 : 0,
  accounts: [],
  days: Number(to.slice(8)) - Number(from.slice(8)) + 1,
  covered_days:
    covered ?? (coverage === 'none' ? 0 : Number(to.slice(8)) - Number(from.slice(8)) + 1),
  coverage,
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
  let opened: { kind: Kind; from: string; to: string }[];

  function show(
    kind: Kind = 'spend',
    series: typeof SERIES | null = SERIES,
    state: LoadState = 'ready',
  ) {
    retried = 0;
    opened = [];
    fixture = TestBed.createComponent(DashTrend);
    fixture.componentRef.setInput('kind', kind);
    fixture.componentRef.setInput('series', series);
    fixture.componentRef.setInput('state', state);
    fixture.componentInstance.retry.subscribe(() => retried++);
    fixture.componentInstance.openMonth.subscribe((m) => opened.push(m));
    fixture.detectChanges();
  }

  function click(i: number) {
    cols()[i].dispatchEvent(new MouseEvent('click', { bubbles: true }));
    fixture.detectChanges();
  }

  const root = () => fixture.nativeElement as HTMLElement;
  const cols = () => [...root().querySelectorAll<SVGGElement>('.chart g.col')];
  const bars = () => [...root().querySelectorAll<SVGRectElement>('.chart rect.bar')];
  const segs = () => [...root().querySelectorAll<SVGRectElement>('.chart rect.seg')];
  const pressed = () => cols().map((c) => c.getAttribute('aria-pressed'));
  const link = () => root().querySelector<HTMLButtonElement>('button.view')!;
  const tip = () => flat(root().querySelector('.chart .tip text'));

  const A = {
    account_id: 1,
    name: 'Test Savings',
    spend_paise: 100_000,
    income_paise: 600_000,
    invested_paise: 20_000,
  };
  const B = {
    account_id: 2,
    name: 'Test Credit Card',
    spend_paise: 50_000,
    income_paise: 0,
    invested_paise: 70_000,
  };
  const withAccounts = (): typeof SERIES => ({
    before: SERIES.before,
    within: [{ ...SERIES.within[0], accounts: [A, B] }],
  });

  it('is named by the chosen figure', () => {
    show('spend');
    expect(flat(root().querySelector('h2'))).toBe('Spends by month');
    show('income');
    expect(flat(root().querySelector('h2'))).toBe('Income by month');
    show('invest');
    expect(flat(root().querySelector('h2'))).toBe('Invested by month');
  });

  it('has a column for each month, and the last month of the range is the one chosen to begin with', () => {
    show('spend');
    expect(cols().length).toBe(4);
    expect(pressed()).toEqual(['false', 'false', 'false', 'true']);
    expect(cols().map((c) => c.getAttribute('aria-label'))).toEqual([
      'Jul 2026: ₹1,000.00',
      'Aug 2026: ₹3,000.00',
      'Sep 2026: ₹2,000.00',
      'Oct 2026: ₹1,500.00',
    ]);
  });

  it('begins on the last month of the range that has some of the figure, not an empty one', () => {
    show('invest', {
      before: [],
      within: [
        month('2026-09', '2026-09-01', '2026-09-30', 1, 1, 5_000),
        month('2026-10', '2026-10-01', '2026-10-31', 1, 1, 0),
      ],
    });
    expect(pressed()).toEqual(['true', 'false']);
    expect(link().disabled).toBe(false);
  });

  it('draws the months that are not chosen as grey bars, those before the range darker, and a part month lighter', () => {
    show('spend');
    expect(bars().length).toBe(3);
    expect(bars().map((b) => b.classList.contains('before'))).toEqual([true, true, true]);
    expect(segs().map((r) => r.classList.contains('part'))).toEqual([true]);
    show('spend', {
      before: SERIES.before.slice(0, 1),
      within: [month('2026-09', '2026-09-01', '2026-09-30', 200_000), SERIES.within[0]],
    });
    expect(bars().map((b) => b.classList.contains('before'))).toEqual([true, false]);
  });

  it('makes the tallest column the month with the most', () => {
    show('spend');
    click(1);
    const h = [...bars(), ...segs()].map((r) => Number(r.getAttribute('height')));
    expect(Math.max(...h)).toBe(Number(segs()[0].getAttribute('height')));
    expect(segs().length).toBe(1);
  });

  it('says the highest and lowest months, the part month so far, and the average of the full ones', () => {
    show('spend');
    expect(flat(root().querySelector('.summary'))).toBe(
      'Spends were highest in Aug 2026 (₹3,000.00) and lowest in Jul 2026 (₹1,000.00). 1–26 Oct: ₹1,500.00. ' +
        'The dotted line is the average of the full months, ₹2,000.00.',
    );
    expect(root().querySelector('.chart line.avg')).not.toBeNull();
    expect(flat(root().querySelector('.chart .pill text'))).toBe('avg ₹2,000');
  });

  it('draws a dashed guide between the months and at both ends', () => {
    show('spend');
    expect(root().querySelectorAll('.chart line.guide').length).toBe(5);
  });

  it('says the total of the chosen month in a callout above its column', () => {
    show('spend');
    expect(tip()).toBe('₹1,500');
  });

  it('names the highest and the latest month above their bars, never the chosen one', () => {
    const labels = () => [...root().querySelectorAll('.chart .val')].map((t) => flat(t));
    show('spend');
    expect(labels()).toEqual(['₹3,000']);
    // Aug is chosen now; Oct's label would sit on the average line, so it is left out.
    click(1);
    expect(labels()).toEqual([]);
  });

  it('chooses another month when its column is clicked or Enter or Space is pressed on it', () => {
    show('spend');
    click(1);
    expect(pressed()).toEqual(['false', 'true', 'false', 'false']);
    expect(tip()).toBe('₹3,000');
    cols()[0].dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
    fixture.detectChanges();
    expect(pressed()[0]).toBe('true');
    cols()[2].dispatchEvent(new KeyboardEvent('keydown', { key: ' ', bubbles: true }));
    fixture.detectChanges();
    expect(pressed()[2]).toBe('true');
  });

  it('splits the chosen month by account, with a legend, in the order the API gives them', () => {
    show('spend', withAccounts());
    expect(segs().length).toBe(2);
    expect(segs().map((r) => r.getAttribute('data-account'))).toEqual([
      'Test Savings',
      'Test Credit Card',
    ]);
    const [a, b] = segs().map((r) => Number(r.getAttribute('height')));
    expect(a / b).toBeCloseTo(2, 1); // ₹1,000.00 against ₹500.00
    expect([...root().querySelectorAll('.legend span')].map((x) => flat(x))).toEqual([
      'Test Savings',
      'Test Credit Card',
    ]);
  });

  it('splits by the chosen figure, and leaves out an account with none of it', () => {
    show('income', withAccounts());
    expect(segs().map((r) => r.getAttribute('data-account'))).toEqual(['Test Savings']);
    expect([...root().querySelectorAll('.legend span')].map((x) => flat(x))).toEqual([
      'Test Savings',
    ]);
    show('invest', withAccounts());
    expect(segs().map((r) => r.getAttribute('data-account'))).toEqual([
      'Test Savings',
      'Test Credit Card',
    ]);
  });

  it('names the legend as a group, so its label is a permitted use of aria-label', () => {
    expect(root().querySelector('.legend')?.getAttribute('role')).toBe('group');
  });

  it('draws one block, and no legend, for a month that has no accounts to split by', () => {
    show('spend');
    expect(segs().length).toBe(1);
    expect(root().querySelectorAll('.legend span').length).toBe(0);
  });

  it('offers the transactions of the chosen month, for the chosen figure', () => {
    show('spend');
    expect(flat(link())).toBe('View Oct 2026 transactions');
    link().click();
    expect(opened).toEqual([{ kind: 'spend', from: '2026-10-01', to: '2026-10-26' }]);
    click(1);
    expect(flat(link())).toBe('View Aug 2026 transactions');
    link().click();
    expect(opened[1]).toEqual({ kind: 'spend', from: '2026-08-01', to: '2026-08-31' });
    show('income');
    click(0);
    link().click();
    expect(opened).toEqual([{ kind: 'income', from: '2026-07-01', to: '2026-07-31' }]);
  });

  it('cannot open a month that has none of the chosen figure', () => {
    show('invest', {
      before: [month('2026-09', '2026-09-01', '2026-09-30', 1, 1, 5)],
      within: [month('2026-10', '2026-10-01', '2026-10-31', 1_000, 0, 0)],
    });
    expect(link().disabled).toBe(true);
    click(0);
    expect(link().disabled).toBe(false);
  });

  it('describes the chart in words for a screen reader', () => {
    show('spend');
    expect(root().querySelector('.chart svg')?.getAttribute('aria-label')).toBe(
      '4 months from Jul to Oct; highest ₹3,000.00',
    );
  });

  it('follows the chosen figure', () => {
    show('income');
    expect(flat(root().querySelector('.summary'))).toContain(
      'Income was highest in Jul 2026 (₹9,000.00)',
    );
    expect(cols().length).toBe(4);
    expect(tip()).toBe('₹6,000');
  });

  it('has a table of the same numbers, closed to begin with', () => {
    show('spend');
    const details = root().querySelector('details.tbl') as HTMLDetailsElement;
    expect(details.open).toBe(false);
    expect([...root().querySelectorAll('thead th')].map((th) => flat(th))).toEqual([
      'Month',
      'Spends',
      'Income',
      'Invested',
    ]);
    expect(
      [...root().querySelectorAll('tbody tr')].map((r) => [...r.children].map((c) => flat(c))),
    ).toEqual([
      ['Jul 2026 · before', '₹1,000.00', '₹9,000.00', '₹500.00'],
      ['Aug 2026 · before', '₹3,000.00', '₹8,000.00', '₹700.00'],
      ['Sep 2026 · before', '₹2,000.00', '₹7,000.00', '₹600.00'],
      ['Oct 2026 (1–26)', '₹1,500.00', '₹6,000.00', '₹900.00'],
    ]);
  });

  it('has no average line when no month is whole', () => {
    show('spend', { before: [], within: [month('2026-10', '2026-10-01', '2026-10-04', 5_000)] });
    expect(root().querySelector('.chart line.avg')).toBeNull();
    expect(flat(root().querySelector('.summary'))).not.toContain('dotted line');
    expect(root().querySelector('.chart .pill')).toBeNull();
  });

  it('says to choose a month, and that a lighter column is part of one', () => {
    show('spend');
    expect(flat(root().querySelector('.meta'))).toBe('Choose a month · lighter: part of a month');
    show('spend', {
      before: [],
      within: [
        month('2026-09', '2026-09-01', '2026-09-30', 1_000),
        month('2026-10', '2026-10-01', '2026-10-31', 2_000),
      ],
    });
    expect(flat(root().querySelector('.meta'))).toBe('Choose a month');
  });

  it('says it is loading, and has no bars', () => {
    show('spend', null, 'loading');
    expect(root().querySelector('[role="status"]')?.textContent).toContain('Loading the months');
    expect(cols().length).toBe(0);
  });

  it('says it could not load, with a retry that asks again', () => {
    show('spend', null, 'error');
    expect(root().querySelector('[role="alert"]')?.textContent).toContain(
      'Could not load the months',
    );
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

  describe('statement coverage of a month', () => {
    // July is covered, August in part, September not at all, and October (the range) is covered.
    const gapped = (): typeof SERIES => ({
      before: [
        SERIES.before[0],
        month('2026-08', '2026-08-01', '2026-08-31', 300_000, 800_000, 70_000, 'partial', 20),
        month('2026-09', '2026-09-01', '2026-09-30', 0, 0, 0, 'none'),
      ],
      within: SERIES.within,
    });

    it('draws a month with no statement as a hatched placeholder, not as a bar of zero', () => {
      show('spend', gapped());
      expect(root().querySelectorAll('.chart rect.nodata')).toHaveLength(1);
      expect(bars()).toHaveLength(2); // Jul and Aug are bars, Sep has none, Oct is the chosen month
      expect(cols()[2].getAttribute('aria-label')).toBe('Sep 2026: no statement');
    });

    it('draws a month covered in part as a bar flagged incomplete', () => {
      show('spend', gapped());
      expect(root().querySelectorAll('.chart rect.bar.incomplete')).toHaveLength(1);
      expect(cols()[1].getAttribute('aria-label')).toBe('Aug 2026: ₹3,000.00, incomplete');
    });

    it('counts only fully covered months in the highest, lowest and average, and says how many it left out', () => {
      show('spend', gapped());
      const said = flat(root().querySelector('.summary'));
      // July (₹1,000) and October (₹1,500, the part month so far) are the covered ones; August's ₹3,000 is incomplete
      expect(said).toContain('highest in Oct 2026 (₹1,500.00)');
      expect(said).toContain('lowest in Jul 2026 (₹1,000.00)');
      expect(said).toContain('2 months are not counted: 1 with no statement and 1 with statements missing for some days.');
      expect(said).not.toContain('Aug 2026 (₹3,000');
      expect(flat(root().querySelector('.chart .pill text'))).toBe('avg ₹1,000'); // July alone: October is part of a month
    });

    it('says there is no highest, lowest or average when no month is fully covered', () => {
      show('spend', {
        before: [month('2026-08', '2026-08-01', '2026-08-31', 300_000, 0, 0, 'partial', 20)],
        within: [month('2026-09', '2026-09-01', '2026-09-30', 0, 0, 0, 'none')],
      });
      expect(flat(root().querySelector('.summary'))).toBe(
        'No month here is fully covered by statements, so there is no highest, lowest or average.',
      );
      expect(root().querySelector('.chart line.avg')).toBeNull();
    });

    it('says in the callout and under the chart which statements are missing for the chosen month', () => {
      show('spend', gapped());
      click(2);
      expect(tip()).toBe('No statement');
      expect(flat(root().querySelector('[data-test="month-coverage"]'))).toBe(
        'Sep 2026: no statement covers it, so no figure is shown rather than ₹0.',
      );
      click(1);
      expect(flat(root().querySelector('[data-test="month-coverage"]'))).toBe(
        'Aug 2026: statements from every account cover 20 of 31 days, so this figure is incomplete.',
      );
    });

    it('cannot open the transactions of a month with no statement', () => {
      show('spend', gapped());
      click(2);
      expect(link().disabled).toBe(true);
    });

    it('says No statement in the table, not zero, and flags a month covered in part', () => {
      show('spend', gapped());
      const rows = [...root().querySelectorAll('tbody tr')].map((r) => flat(r));
      expect(rows[2]).toContain('No statement');
      expect(rows[2]).not.toContain('₹0');
      expect(rows[1]).toContain('incomplete');
    });

    it('explains the hatching in the legend only when a month needs it', () => {
      show('spend', SERIES);
      expect(root().querySelector('.nodata-key')).toBeNull();
      show('spend', gapped());
      expect(root().querySelector('.nodata-key')).not.toBeNull();
    });
  });
});
