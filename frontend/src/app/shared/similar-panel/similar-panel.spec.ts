import { readFileSync } from 'node:fs';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { AccountsService } from '../../accounts.service';
import { CategoriesService } from '../../categories.service';
import { SimilarRows } from '../../models/transaction';
import { account } from '../../testing/account-fixture';
import { category, similarRows, txn } from '../../testing/transaction-fixture';
import { SimilarPanel } from './similar-panel';

describe('SimilarPanel', () => {
  let fixture: ComponentFixture<SimilarPanel>;
  let applied: { ids: number[]; handSetIds: number[] }[];
  let dismissed: number;

  const rows = [
    txn({ id: 10, txn_date: '2026-02-01', narration: 'UPI-TEST ONE', category_key: 'food', category_source: 'rule', person_name: 'Test Person One' }),
    txn({ id: 11, txn_date: '2026-01-15', narration: 'UPI-TEST TWO', account_id: 2, direction: 'credit', amount_paise: 50_000, category_key: 'food', category_source: 'rule' }),
    txn({ id: 12, txn_date: '2026-01-10', narration: 'UPI-TEST THREE' }),
  ];

  function create(kind: 'category' | 'person', similar: SimilarRows = similarRows(rows)) {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    TestBed.inject(AccountsService).accounts.set([account(), account({ id: 2, name: 'Test Current' })]);
    TestBed.inject(CategoriesService).categories.set([category()]);
    fixture = TestBed.createComponent(SimilarPanel);
    fixture.componentRef.setInput('heading', 'Also apply Food & Dining to 3 similar rows?');
    fixture.componentRef.setInput('kind', kind);
    fixture.componentRef.setInput('similar', similar);
    applied = [];
    dismissed = 0;
    fixture.componentInstance.apply.subscribe((pick) => applied.push(pick));
    fixture.componentInstance.dismiss.subscribe(() => dismissed++);
    fixture.detectChanges();
  }

  const root = () => fixture.nativeElement as HTMLElement;
  const button = (label: string) => [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === label)!;
  const checks = () => [...root().querySelectorAll<HTMLInputElement>('input[type="checkbox"]')];
  const items = () => [...root().querySelectorAll('li')].map((li) => li.textContent?.replace(/\s+/g, ' ').trim() ?? '');

  it('is a labelled section with the heading, and says what the rows share', () => {
    create('category');
    expect(root().querySelector('section')?.getAttribute('aria-label')).toBe('Similar rows');
    expect(root().querySelector('h3')?.textContent).toContain('Also apply Food & Dining to 3 similar rows?');
    expect(root().textContent).toContain('the same VPA testshop@ybl');
  });

  it('names a match by name as a name', () => {
    create('category', similarRows(rows, { basis: 'name', match: 'Test Payee One' }));
    expect(root().textContent).toContain('the same name Test Payee One');
  });

  it('lists every row with its date, account, narration and signed amount, all ticked', () => {
    create('category');
    expect(items().length).toBe(3);
    expect(items()[0]).toContain('01 Feb 2026');
    expect(items()[0]).toContain('Test Savings');
    expect(items()[0]).toContain('UPI-TEST ONE');
    expect(items()[0]).toContain('−₹123.45 Dr');
    expect(items()[1]).toContain('Test Current');
    expect(items()[1]).toContain('+₹500.00 Cr');
    expect(checks().every((c) => c.checked)).toBe(true);
  });

  it('puts the narration on a line of its own, under the date, account and amount', () => {
    create('category');
    const text = items()[0];
    expect(text.indexOf('01 Feb 2026')).toBeLessThan(text.indexOf('−₹123.45'));
    expect(text.indexOf('−₹123.45')).toBeLessThan(text.indexOf('UPI-TEST ONE'));
    const css = readFileSync(`${process.cwd()}/src/app/shared/similar-panel/similar-panel.scss`, 'utf8');
    expect(css).toMatch(/'check when amt'\s*'\. what what'/);
    expect(css).toContain('max-height: min(360px, 50vh)');
  });

  it('keeps its template in UTF-8', () => {
    const html = readFileSync(`${process.cwd()}/src/app/shared/similar-panel/similar-panel.html`, 'utf8');
    expect(html).not.toContain('�');
  });

  it('shows the category each row has now, and who set it', () => {
    create('category');
    expect(items()[0]).toContain('Now: Food & Dining (by rule)');
    expect(items()[1]).toContain('Now: Food & Dining (by rule)');
    expect(items()[2]).toContain('Now: Untagged');
  });

  it('shows the person each row has now', () => {
    create('person');
    expect(items()[0]).toContain('Now: Test Person One');
    expect(items()[2]).toContain('Now: No person');
  });

  it('sends the ticked rows, in the order listed', () => {
    create('category');
    checks()[1].click();
    fixture.detectChanges();
    expect(button('Apply to 2 rows').disabled).toBe(false);
    button('Apply to 2 rows').click();
    expect(applied).toEqual([{ ids: [10, 12], handSetIds: [] }]);
  });

  it('counts one row in the singular', () => {
    create('category');
    checks()[0].click();
    checks()[1].click();
    fixture.detectChanges();
    expect(button('Apply to 1 row')).toBeDefined();
  });

  it('selects none and all', () => {
    create('category');
    button('Select none').click();
    fixture.detectChanges();
    expect(checks().some((c) => c.checked)).toBe(false);
    expect(button('Apply to 0 rows').disabled).toBe(true);
    button('Select all').click();
    fixture.detectChanges();
    expect(checks().every((c) => c.checked)).toBe(true);
  });

  it('sends nothing with nothing ticked', () => {
    create('category');
    button('Select none').click();
    fixture.detectChanges();
    fixture.componentInstance['send']();
    expect(applied).toEqual([]);
  });

  it('says "only this row" without sending anything', () => {
    create('category');
    button('No, only this row').click();
    expect(dismissed).toBe(1);
    expect(applied).toEqual([]);
  });

  it('puts the focus on the safe choice when it opens', () => {
    create('category');
    expect(document.activeElement).toBe(button('No, only this row'));
  });

  it('disables Apply and does not send while busy', () => {
    create('category');
    fixture.componentRef.setInput('busy', true);
    fixture.detectChanges();
    expect(button('Apply to 3 rows').disabled).toBe(true);
    fixture.componentInstance['send']();
    expect(applied).toEqual([]);
  });

  it('shows a reason beside the list', () => {
    create('category');
    fixture.componentRef.setInput('problem', 'The similar rows changed since you looked.');
    fixture.detectChanges();
    expect(root().querySelector('[role="alert"]')?.textContent).toContain('changed since you looked');
  });

  it('ticks every row again when a new list arrives', () => {
    create('category');
    checks()[0].click();
    fixture.detectChanges();
    fixture.componentRef.setInput('similar', similarRows([rows[0], rows[2]]));
    fixture.detectChanges();
    expect(checks().length).toBe(2);
    expect(checks().every((c) => c.checked)).toBe(true);
  });

  describe('rows set by hand', () => {
    const mine = [
      txn({ id: 20, txn_date: '2026-01-05', narration: 'UPI-TEST FOUR', category_key: 'food', category_source: 'manual' }),
      txn({ id: 21, txn_date: '2026-01-04', narration: 'UPI-TEST FIVE', category_key: 'food', category_source: 'manual' }),
    ];
    const heading = () => root().querySelector('h4.by-hand')?.textContent?.trim();
    const hand = () => [...root().querySelectorAll('ul.similar')].at(-1)!.querySelectorAll('li');

    it('lists them apart, unticked, and says whose choice they are', () => {
      create('category', similarRows([...rows, ...mine]));
      expect(heading()).toBe('Set by you');
      expect(root().textContent).toContain('listed apart and change only if you tick them');
      expect(items()).toHaveLength(5);
      expect(hand()[0].textContent?.replace(/\s+/g, ' ')).toContain('Now: Food & Dining (by you)');
      expect(checks().map((x) => x.checked)).toEqual([true, true, true, false, false]);
      expect(button('Apply to 3 rows')).toBeDefined();
    });

    it('lists nothing apart, and says nothing about them, when there are none', () => {
      create('category');
      expect(heading()).toBeUndefined();
      expect(root().textContent).not.toContain('set by hand');
    });

    it('sends a ticked one apart from the ordinary rows', () => {
      create('category', similarRows([...rows, ...mine]));
      checks()[3].click();
      fixture.detectChanges();
      button('Apply to 4 rows').click();
      expect(applied).toEqual([{ ids: [10, 11, 12], handSetIds: [20] }]);
    });

    it('is not ticked by Select all, and is left alone by Select none', () => {
      create('category', similarRows([...rows, ...mine]));
      checks()[4].click();
      button('Select none').click();
      fixture.detectChanges();
      expect(checks().map((x) => x.checked)).toEqual([false, false, false, false, true]);
      button('Select all').click();
      fixture.detectChanges();
      expect(checks().map((x) => x.checked)).toEqual([true, true, true, false, true]);
    });

    it('offers only them when no ordinary row is left, with nothing ticked', () => {
      create('category', similarRows(mine));
      expect(button('Select all')).toBeUndefined();
      expect(button('Apply to 0 rows').disabled).toBe(true);
      checks()[1].click();
      fixture.detectChanges();
      button('Apply to 1 row').click();
      expect(applied).toEqual([{ ids: [], handSetIds: [21] }]);
    });

    it('goes by the person for a person, not by the category', () => {
      const chosen = txn({ id: 22, narration: 'UPI-TEST SIX', person_id: 3, person_name: 'Test Person Two', person_source: 'manual' });
      const byCategory = txn({ id: 23, narration: 'UPI-TEST SEVEN', category_key: 'food', category_source: 'manual' });
      create('person', similarRows([chosen, byCategory]));
      expect(checks().map((x) => x.checked)).toEqual([true, false]);
      expect(hand()).toHaveLength(1);
      expect(items()[1]).toContain('Now: Test Person Two');
    });

    it('starts again with none of them ticked when a new list arrives', () => {
      create('category', similarRows([...rows, ...mine]));
      checks()[3].click();
      fixture.detectChanges();
      fixture.componentRef.setInput('similar', similarRows([rows[0], mine[0]]));
      fixture.detectChanges();
      expect(checks().map((x) => x.checked)).toEqual([true, false]);
    });
  });

  it('shows Retry beside a problem only when told the save can be tried again, and sends the ticked rows', () => {
    create('category');
    fixture.componentRef.setInput('problem', 'Not saved');
    fixture.detectChanges();
    expect(button('Retry')).toBeUndefined();
    fixture.componentRef.setInput('retryable', true);
    fixture.detectChanges();
    checks()[0].click();
    fixture.detectChanges();
    button('Retry').click();
    expect(applied).toEqual([{ ids: [11, 12], handSetIds: [] }]);
  });
});
