import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { Account } from '../../models/account';
import { ReportSummary } from '../../models/report';
import { account } from '../../testing/account-fixture';
import { flat } from '../../testing/dialog-helpers';
import { group, summary } from '../../testing/report-fixture';
import { WaitingService } from '../../waiting.service';
import { DashNeeds } from './dash-needs';

describe('DashNeeds (what waits for you, and what each count is of)', () => {
  let fixture: ComponentFixture<DashNeeds>;
  let untagged: number;
  let imports: number;

  beforeEach(() => TestBed.configureTestingModule({ providers: [provideRouter([])] }));

  function show(s: ReportSummary = summary(), accounts: Account[] = [], name: string | null = null) {
    untagged = 0;
    imports = 0;
    fixture = TestBed.createComponent(DashNeeds);
    fixture.componentRef.setInput('summary', s);
    fixture.componentRef.setInput('accounts', accounts);
    fixture.componentRef.setInput('rangeLabel', '1–26 Oct 2026');
    fixture.componentRef.setInput('accountName', name);
    fixture.componentInstance.openUntagged.subscribe(() => untagged++);
    fixture.componentInstance.importStatement.subscribe(() => imports++);
    fixture.detectChanges();
  }

  const root = () => fixture.nativeElement as HTMLElement;
  const row = (id: string) => root().querySelector(`[data-need="${id}"]`);
  const ids = () => [...root().querySelectorAll('[data-need]')].map((e) => e.getAttribute('data-need'));
  const clean = () => summary({ expense: group([{ key: 'groceries', label: 'Groceries', count: 1, amount_paise: 100_000 }]) });

  it('lists untagged spends, less the rows of a suggested transfer, which have a line of their own', () => {
    show(
      summary({
        expense: group([
          { key: null, label: 'Untagged', count: 3, amount_paise: 500_000, pending_count: 1, pending_paise: 300_000 },
        ]),
      }),
    );
    expect(flat(row('untagged'))).toContain('2 spends are untagged (₹2,000.00)');
  });

  it('opens the untagged spends from its action', () => {
    show();
    row('untagged')!.querySelector<HTMLButtonElement>('button')!.click();
    expect(untagged).toBe(1);
  });

  describe('counts that are of the range on show, and counts that are not', () => {
    it('counts the suggested transfers of the range, and says how many there are in all', () => {
      TestBed.inject(WaitingService).counts.set({ recurring: 0, transfers: 7, people: 0 });
      show(summary({ pending: { count: 2, amount_paise: 450_000 } }));
      const text = flat(row('transfers'));
      expect(text).toContain('2 suggested transfers (₹4,500.00) are in your totals until you decide');
      expect(text).toContain('7 in all accounts and dates');
    });

    it('does not repeat the total when the range holds all of them', () => {
      TestBed.inject(WaitingService).counts.set({ recurring: 0, transfers: 2, people: 0 });
      show(summary({ pending: { count: 2, amount_paise: 450_000 } }));
      expect(flat(row('transfers'))).not.toContain('in all');
    });

    it('says the recurring payments and payee pairs are of all accounts and dates', () => {
      TestBed.inject(WaitingService).counts.set({ recurring: 2, transfers: 0, people: 1 });
      show(clean());
      expect(flat(row('recurring'))).toBe('2 recurring payments to confirm · all accounts and datesReview');
      expect(flat(row('people'))).toContain('1 pair of payees may be the same person · all accounts and dates');
    });
  });

  describe('missing statements', () => {
    it('names the account and days for one account, from the coverage data', () => {
      show(
        summary({
          coverage: [{ account_id: 1, account_name: 'Test Savings', last_covered: null, missing: [{ date_from: '2026-10-20', date_to: '2026-10-26' }] }],
        }),
      );
      expect(flat(row('gaps'))).toContain('Test Savings: no statement for 20–26 Oct');
      row('gaps')!.querySelector<HTMLButtonElement>('button')!.click();
      expect(imports).toBe(1);
    });
  });

  describe('credit card bills', () => {
    const bill = () =>
      summary({ expense: group([{ key: 'credit_card_payment', label: 'Credit card bill', count: 1, amount_paise: 800_000 }]) });

    it('says a bill is counted as a spend, when a card account exists', () => {
      show(bill(), [account({ id: 2, kind: 'credit_card', name: 'Test Card' })]);
      expect(flat(row('card'))).toContain('Credit card bills (₹8,000.00) count as spends');
    });

    it('says nothing when there is no card account to be counted twice with', () => {
      show(bill(), [account({ id: 1 })]);
      expect(row('card')).toBeNull();
    });
  });

  describe('when nothing waits', () => {
    it('says it is all clear for the range, and for the account when narrowed, and what it did not check by them', () => {
      show(clean());
      expect(ids()).toEqual([]);
      expect(flat(root().querySelector('[data-test="all-clear"]'))).toBe(
        'All clear for 1–26 Oct 2026: no untagged spends, suggested transfers or missing statements. Nothing waits in Recurring or Payees, which are counted across all accounts and dates.',
      );
      show(clean(), [], 'Test Savings');
      expect(flat(root().querySelector('[data-test="all-clear"]'))).toContain('All clear for 1–26 Oct 2026 in Test Savings:');
    });

    it('is not said while a recurring payment waits, even with a clean range', () => {
      TestBed.inject(WaitingService).counts.set({ recurring: 1, transfers: 0, people: 0 });
      show(clean());
      expect(root().querySelector('[data-test="all-clear"]')).toBeNull();
      expect(ids()).toEqual(['recurring']);
    });
  });
});
