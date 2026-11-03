import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, TestRequest, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { Account } from '../../models/account';
import { MissedPair, TransferLink, TransferPage, TransferStatus } from '../../models/transfer';
import { account } from '../../testing/account-fixture';
import { cashInLink, cashOutLink, link, missedPage, missedPair, sweepLink, transferPage } from '../../testing/transfer-fixture';
import { Transfers } from './transfers';

const url = (status: TransferStatus, offset = 0) => `/api/transfers?status=${status}&limit=50&offset=${offset}`;
const MISSES = '/api/transfers/possible-misses';

describe('Transfers page', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<Transfers>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [Transfers],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(Transfers);
    fixture.detectChanges();
  });

  afterEach(() => http.verify());

  const root = () => fixture.nativeElement as HTMLElement;
  const text = () => root().textContent?.replace(/\s+/g, ' ') ?? '';
  const button = (label: string) => [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === label);
  const cards = () => [...root().querySelectorAll('li.link')];

  // The page also asks for the pairs it could not offer, to put their count on the tab.
  function show(
    items: TransferLink[],
    status: TransferStatus = 'suggested',
    accounts: Account[] = [],
    over: Partial<TransferPage> = {},
    misses: MissedPair[] = [],
  ) {
    http.expectOne('/api/accounts').flush(accounts);
    http.expectOne(url(status)).flush(transferPage(items, over));
    http.expectOne(MISSES).flush(missedPage(misses));
    fixture.detectChanges();
  }

  // The list reloads after every action; answer it with the list as it is then.
  function reload(items: TransferLink[], status: TransferStatus = 'suggested') {
    http.expectOne(url(status)).flush(transferPage(items));
    fixture.detectChanges();
  }

  function refuse(r: TestRequest, code: string, message: string, status = 409) {
    r.flush({ detail: { code, message } }, { status, statusText: String(status) });
    fixture.detectChanges();
  }

  function openTab(label: string, status: TransferStatus, items: TransferLink[], counts?: Partial<TransferPage>) {
    button(label)!.click();
    http.expectOne(url(status)).flush(transferPage(items, counts));
    fixture.detectChanges();
  }

  describe('states', () => {
    it('says it is loading while the requests are out', () => {
      expect(root().querySelector('[role="status"]')?.textContent).toContain('Loading');
      show([]);
    });

    it('says what to do when nothing is suggested', () => {
      show([]);
      expect(text()).toContain('No suggested transfers');
      expect(text()).toContain('confirm your name on the Accounts page');
      expect(root().querySelector('ul.links')).toBeNull();
    });

    it('shows a plain error with a working retry', () => {
      http.expectOne('/api/accounts').flush([]);
      http.expectOne(MISSES).flush(missedPage([]));
      http.expectOne(url('suggested')).flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('Could not load the transfers');
      button('Retry')!.click();
      http.expectOne(url('suggested')).flush(transferPage([link()]));
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')).toBeNull();
      expect(cards().length).toBe(1);
    });
  });

  describe('the intro', () => {
    it('says in two lines what a transfer is, and folds how suggestions work', () => {
      show([]);
      const lede = root().querySelector('.lede')!.textContent?.replace(/\s+/g, ' ').trim();
      expect(lede).toBe(
        'Money you move between your own accounts is not income or spending. Pairs are only suggested, with the evidence, and nothing counts as a transfer until you confirm it.',
      );
      const fold = root().querySelector<HTMLDetailsElement>('details.fold')!;
      expect(fold.open).toBe(false);
      expect(fold.querySelector('summary')?.textContent?.trim()).toBe('How suggestions work');
      expect(fold.textContent).toContain('up to 3 days apart in two accounts');
      expect(fold.querySelector('a')?.getAttribute('href')).toBe('/accounts');
    });
  });

  describe('cash', () => {
    const cashAccount = (id = 4) => account({ id, kind: 'cash', bank: null, name: 'Test Cash', account_no_masked: null });

    it('shows an ATM withdrawal going to the cash account, which has no statement', () => {
      show([cashOutLink()], 'suggested', [account(), cashAccount()]);
      const card = cards()[0].textContent?.replace(/\s+/g, ' ') ?? '';
      expect(card).toContain('₹5,000.00');
      expect(card).toContain('ATM WDL TEST BRANCH');
      expect(card).toContain('Test Cash');
      expect(card).toContain('Your cash account has no statement.');
      expect(card).not.toContain('No statement rows for this account.');
      expect(card).not.toContain('Balance as of');
      expect([...cards()[0].querySelectorAll('.evidence li .why')].map((li) => li.textContent?.trim())).toEqual([
        'ATM withdrawal: this debit may be cash moved to your cash account.',
      ]);
    });

    it('shows a cash deposit coming from the cash account on the debit side', () => {
      show([cashInLink()], 'suggested', [account(), cashAccount()]);
      const legs = [...cards()[0].querySelectorAll('section.leg')].map((l) => l.textContent?.replace(/\s+/g, ' ').trim());
      expect(cards()[0].querySelector('section.leg h3')?.textContent).toBe('Debit');
      expect(legs[0]).toContain('Test Cash');
      expect(legs[0]).toContain('Your cash account has no statement.');
      expect(legs[1]).toContain('CSH DEP (CDM) TEST BRANCH');
    });

    it('keeps the plain wording for an account that is not cash', () => {
      show([sweepLink()], 'suggested', [account(), account({ id: 3, kind: 'deposit', name: 'Test SBI MOD' })]);
      expect(cards()[0].textContent).toContain('No statement rows for this account.');
      expect(cards()[0].textContent).not.toContain('Your cash account');
    });

    it('can be confirmed like any other suggestion, and nothing is sent by showing it', () => {
      show([cashOutLink()], 'suggested', [account(), cashAccount()]);
      http.expectNone('/api/transfers/4/confirm');
      expect(root().querySelector('button.primary[aria-label^="Confirm"]')?.getAttribute('aria-label')).toBe(
        'Confirm the transfer of 10 Mar 2026 from Test Savings to Test Cash',
      );
    });

    it('explains in the fold how cash is suggested', () => {
      show([]);
      const fold = root().querySelector('details.fold')!.textContent?.replace(/\s+/g, ' ') ?? '';
      expect(fold).toContain('ATM withdrawal');
      expect(fold).toContain('cash deposit');
      expect(fold).toContain('exactly one cash account');
    });

    it('says why nothing is suggested when there are two cash accounts', () => {
      show([], 'suggested', [account(), cashAccount(4), cashAccount(5)]);
      expect(text()).toContain('You have 2 cash accounts.');
      expect(text()).toContain('ATM withdrawals and cash deposits are not suggested');
    });

    it('stays quiet with one cash account, or none', () => {
      show([], 'suggested', [account(), cashAccount()]);
      expect(text()).not.toContain('cash accounts.');
    });
  });

  describe('a suggestion', () => {
    describe('the points beside each reason', () => {
      const points = (card: Element) => [...card.querySelectorAll('.evidence li .pts')].map((p) => p.textContent?.trim());
      const total = (card: Element) => card.querySelector('.evidence .total')?.textContent?.replace(/\s+/g, ' ').trim();

      it('shows what each reason added, with its sign, beside its words', () => {
        show([link()]);
        expect(points(cards()[0])).toEqual(['+40', '+20', '+20']);
        const first = cards()[0].querySelector('.evidence li')!;
        expect(first.querySelector('.pts')?.textContent?.trim()).toBe('+40');
        expect(first.querySelector('.why')?.textContent?.trim()).toBe('Same amount.');
      });

      it('adds up to the match strength shown on the card', () => {
        const l = link();
        show([l]);
        const sum = l.reasons.reduce((n, r) => n + r.points, 0);
        expect(sum).toBe(l.score);
        expect(total(cards()[0])).toBe('The points add up to 80 of 100.');
      });

      it('shows a reason that took points away with a minus sign', () => {
        show([link({ score: 60, reasons: [
          { code: 'amount', text: 'Same amount.', points: 70 },
          { code: 'rivals', text: 'Another row fits as well.', points: -10 },
        ] })]);
        expect(points(cards()[0])).toEqual(['+70', '−10']);
        expect(total(cards()[0])).toBe('The points add up to 60 of 100.');
      });

      it('says when the points add up to more than 100, and that 100 is the most', () => {
        show([link({ score: 100, reasons: [
          { code: 'amount', text: 'Same amount.', points: 70 },
          { code: 'date', text: 'Same day.', points: 50 },
        ] })]);
        expect(total(cards()[0])).toBe('The points add up to 120, and 100 of 100 is the most it can be.');
      });

      it('says when the points add up to less than 0, and that 0 is the least', () => {
        show([link({ score: 0, reasons: [
          { code: 'amount', text: 'Same amount.', points: 5 },
          { code: 'rivals', text: 'Another row fits as well.', points: -20 },
        ] })]);
        expect(total(cards()[0])).toBe('The points add up to −15, and 0 of 100 is the least it can be.');
      });

      it('shows a reason that adds nothing as 0', () => {
        show([sweepLink({ score: 0 })]);
        expect(points(cards()[0])).toEqual(['0']);
      });

      it('shows no points on a link you made by hand, which has no match strength', () => {
        show([link({ source: 'manual', score: null, status: 'suggested', reasons: [{ code: 'manual', text: 'You linked these two.', points: 0 }] })]);
        expect(cards()[0].querySelector('.evidence .pts')).toBeNull();
        expect(cards()[0].querySelector('.evidence .total')).toBeNull();
        expect(cards()[0].textContent).toContain('You linked these two.');
      });

      it('reads the sign aloud, since a plus or a dash is easy to miss', () => {
        show([link({ score: 60, reasons: [
          { code: 'amount', text: 'Same amount.', points: 70 },
          { code: 'rivals', text: 'Another row fits as well.', points: -10 },
        ] })]);
        const labels = [...cards()[0].querySelectorAll('.evidence li .pts')].map((p) => p.getAttribute('aria-label'));
        expect(labels).toEqual(['70 points added', '10 points taken away']);
      });
    });

    it('marks the debit leg as out and the credit leg as in', () => {
      show([link()]);
      const legs = [...cards()[0].querySelectorAll('section.leg')];
      expect(legs.map((l) => l.classList.contains('out'))).toEqual([true, false]);
      expect(legs.map((l) => l.classList.contains('in'))).toEqual([false, true]);
    });

    it('pairs the debit with the credit and shows the evidence in words', () => {
      show([link()]);
      const card = cards()[0].textContent?.replace(/\s+/g, ' ') ?? '';
      expect(card).toContain('₹2,500.00');
      expect(card).toContain('Match strength 80 of 100');
      expect([...cards()[0].querySelectorAll('section.leg h3')].map((h) => h.textContent?.trim())).toEqual([
        'Debit',
        'Credit',
      ]);
      expect([...cards()[0].querySelectorAll('section.leg')].map((l) => l.getAttribute('aria-label'))).toEqual([
        'Debit leg',
        'Credit leg',
      ]);
      expect(card).not.toContain('Money out');
      expect(card).not.toContain('Money in');
      expect(card).toContain('Test Savings');
      expect(card).toContain('10 Mar 2026');
      expect(card).toContain('IMPS-TEST DEBIT NARRATION');
      expect(card).toContain('Test Current');
      expect(card).toContain('11 Mar 2026');
      expect(card).toContain('IMPS-TEST CREDIT NARRATION');
      expect([...cards()[0].querySelectorAll('.evidence li .why')].map((li) => li.textContent?.trim())).toEqual([
        'Same amount.',
        '1 day apart.',
        'Debit narration names one of your own names.',
      ]);
    });

    it('says what is counted and what is pending', () => {
      show([link()]);
      expect(text()).toContain('0 confirmed transfers are left out of income and spending totals.');
      expect(text()).toContain('1 suggested transfer is not applied yet.');
    });

    it('names the transfer on each button, so a screen reader can tell them apart', () => {
      show([link()]);
      const confirm = root().querySelector('button.primary[aria-label^="Confirm"]');
      expect(confirm?.getAttribute('aria-label')).toBe(
        'Confirm the transfer of 10 Mar 2026 from Test Savings to Test Current',
      );
    });

    it('shows a sweep with no statement rows and the deposit balance as the statement gave it', () => {
      const deposit = account({
        id: 3,
        kind: 'deposit',
        name: 'Test SBI MOD',
        snapshot: { snapshot_date: '2026-03-31', balance_paise: 20_000_000, source: 'statement_header' },
      });
      show([sweepLink()], 'suggested', [deposit]);
      expect(text()).toContain('No statement rows for this account.');
      expect(text()).toContain('Balance as of 31 Mar 2026, from statement header:');
      expect(text()).toContain('₹2,00,000.00');
      expect(text()).toContain('SBI auto sweep');
    });

    it('does not show a balance for a one-sided leg that is not a deposit with a snapshot', () => {
      show([sweepLink()], 'suggested', [account({ id: 3, kind: 'deposit', snapshot: null })]);
      expect(text()).toContain('No statement rows for this account.');
      expect(text()).not.toContain('Balance as of');
    });
  });

  describe('confirm and reject', () => {
    it('confirm posts, reloads, announces, and can be undone', () => {
      show([link()]);
      button('Confirm')!.click();
      fixture.detectChanges();
      expect(button('Confirm')!.disabled).toBe(true);
      const req = http.expectOne('/api/transfers/1/confirm');
      expect(req.request.method).toBe('POST');
      req.flush(link({ status: 'confirmed' }));
      reload([]);
      expect(root().querySelector('[aria-live="polite"]')?.textContent).toContain('Confirmed. It is now left out');
      expect(cards().length).toBe(0);

      button('Undo')!.click();
      const undo = http.expectOne('/api/transfers/1/unlink');
      expect(undo.request.method).toBe('POST');
      undo.flush({ link: link() });
      reload([link()]);
      expect(root().querySelector('[aria-live="polite"]')?.textContent).toContain('Back to suggestions.');
      expect(cards().length).toBe(1);
    });

    it('reject posts, says it will not come back, and undo restores it', () => {
      show([link()]);
      button('Reject')!.click();
      http.expectOne('/api/transfers/1/reject').flush(link({ status: 'rejected' }));
      reload([]);
      expect(root().querySelector('[aria-live="polite"]')?.textContent).toContain('It will not be suggested again.');

      button('Undo')!.click();
      http.expectOne('/api/transfers/1/restore').flush(link());
      reload([link()]);
      expect(cards().length).toBe(1);
    });

    it('moves the focus to the list heading once the card is gone', async () => {
      show([link()]);
      button('Confirm')!.click();
      http.expectOne('/api/transfers/1/confirm').flush(link({ status: 'confirmed' }));
      reload([]);
      await fixture.whenStable();
      expect(document.activeElement).toBe(root().querySelector('[data-list-heading]'));
    });

    it('shows a refusal beside the card and reloads when the list was out of date', () => {
      show([link()]);
      button('Confirm')!.click();
      refuse(http.expectOne('/api/transfers/1/confirm'), 'not_suggested', 'That transfer is no longer a suggestion.');
      expect(cards()[0].querySelector('[role="alert"]')?.textContent).toContain('no longer a suggestion');
      reload([]);
      expect(button('Confirm')).toBeUndefined();
    });

    it('keeps the card and enables the buttons again after a failure that changes nothing', () => {
      show([link()]);
      button('Reject')!.click();
      refuse(http.expectOne('/api/transfers/1/reject'), 'failed', 'That did not work. Try again.', 500);
      expect(cards().length).toBe(1);
      expect(button('Reject')!.disabled).toBe(false);
    });
  });

  describe('the confirmed and rejected lists', () => {
    it('lists the confirmed with who confirmed them, and unlink returns a matcher link to the suggestions', () => {
      show([link()]);
      openTab('Confirmed (0)', 'confirmed', [link({ status: 'confirmed', decided_at: '2026-03-12T09:00:00+00:00' })]);
      expect(text()).toContain('Confirmed transfers');
      expect(text()).toContain('Confirmed on 12 Mar 2026');
      expect(button('Confirm')).toBeUndefined();

      button('Unlink')!.click();
      http.expectOne('/api/transfers/1/unlink').flush({ link: link() });
      reload([], 'confirmed');
      expect(root().querySelector('[aria-live="polite"]')?.textContent).toContain('It is a suggestion again.');
    });

    it('says a link made by hand is removed when it is unlinked', () => {
      show([]);
      openTab('Confirmed (0)', 'confirmed', [link({ status: 'confirmed', source: 'manual', score: null, decided_at: '2026-03-12T09:00:00+00:00' })]);
      expect(text()).toContain('Linked by you');
      expect(text()).not.toContain('Match strength');
      button('Unlink')!.click();
      http.expectOne('/api/transfers/1/unlink').flush({ link: null });
      reload([], 'confirmed');
      expect(root().querySelector('[aria-live="polite"]')?.textContent).toContain('Unlinked and removed.');
    });

    it('restores a rejected suggestion', () => {
      show([]);
      openTab('Rejected (0)', 'rejected', [link({ status: 'rejected', decided_at: '2026-03-12T09:00:00+00:00' })]);
      expect(text()).toContain('Rejected suggestions');
      expect(text()).toContain('Rejected on 12 Mar 2026');
      button('Restore')!.click();
      http.expectOne('/api/transfers/1/restore').flush(link());
      reload([], 'rejected');
      expect(root().querySelector('[aria-live="polite"]')?.textContent).toContain('Restored.');
    });

    it('says what to do when nothing is confirmed or rejected', () => {
      show([]);
      openTab('Confirmed (0)', 'confirmed', []);
      expect(text()).toContain('No confirmed transfers');
      expect(button('Show suggestions')).toBeDefined();
      openTab('Rejected (0)', 'rejected', []);
      expect(text()).toContain('Nothing rejected');
    });

    it('shows the count in each tab and marks the one shown', () => {
      show([link(), link({ id: 5 })]);
      expect(button('Suggested (2)')!.getAttribute('aria-pressed')).toBe('true');
      expect(button('Confirmed (0)')!.getAttribute('aria-pressed')).toBe('false');
    });
  });

  describe('possible misses', () => {
    const LIST = '/api/transfers/possible-misses';

    const tabs = () => [...root().querySelectorAll('nav.tabs button')].map((b) => b.textContent?.trim());
    // Open pairs that differ by their rows, so each is its own card.
    const pairs = (n: number) =>
      Array.from({ length: n }, (_, i) => {
        const p = missedPair();
        return {
          ...p,
          debit: { ...p.debit, transaction: { ...p.debit.transaction!, id: 100 + i } },
          credit: { ...p.credit, transaction: { ...p.credit.transaction!, id: 200 + i } },
        };
      });

    it('has a tab between Suggested and Confirmed, with the count of pairs still to answer', () => {
      show([]);
      expect(tabs()).toEqual(['Suggested (0)', 'Possible misses (0)', 'Confirmed (0)', 'Rejected (0)']);
    });

    it('counts the open pairs on the tab before it is opened', () => {
      show([], 'suggested', [], {}, pairs(3));
      expect(tabs()[1]).toBe('Possible misses (3)');
    });

    it('leaves the count off when the pairs cannot be loaded, rather than saying 0', () => {
      http.expectOne('/api/accounts').flush([]);
      http.expectOne(url('suggested')).flush(transferPage([]));
      http.expectOne(MISSES).flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(tabs()[1]).toBe('Possible misses');
    });

    it('keeps the count on the tab while the pairs are reloaded on opening it, and follows each answer', () => {
      show([], 'suggested', [], {}, pairs(2));
      button('Possible misses (2)')!.click();
      fixture.detectChanges();
      expect(tabs()[1]).toBe('Possible misses (2)');
      http.expectOne(MISSES).flush(missedPage(pairs(2)));
      fixture.detectChanges();
      button('No')!.click();
      http.expectOne('/api/transfers/possible-misses/answer').flush({ link: null, answered: 1 });
      http.expectOne(MISSES).flush(missedPage(pairs(2).slice(1), { answered: 1 }));
      http.expectOne(url('suggested')).flush(transferPage([])); // an answer refreshes the other tabs' counts
      fixture.detectChanges();
      expect(tabs()[1]).toBe('Possible misses (1)');
    });

    it('opens the pairs without asking for another page of links', () => {
      show([link()]);
      button('Possible misses (0)')!.click();
      fixture.detectChanges();
      http.expectOne(LIST).flush(missedPage([missedPair()]));
      fixture.detectChanges();
      expect(button('Possible misses (1)')!.getAttribute('aria-pressed')).toBe('true');
      expect(root().querySelectorAll('li.miss').length).toBe(1);
      expect(root().querySelector('li.link')).toBeNull();
    });

    it('a Yes refreshes the counts, and going back to Suggested loads the links again', () => {
      show([link()]);
      button('Possible misses (0)')!.click();
      fixture.detectChanges();
      http.expectOne(LIST).flush(missedPage([missedPair()]));
      fixture.detectChanges();
      button('Yes, link')!.click();
      http.expectOne('/api/transfers/possible-misses/answer').flush({ link: link({ status: 'confirmed', source: 'manual' }), answered: 1 });
      http.expectOne(LIST).flush(missedPage([], { answered: 1 }));
      http.expectOne(url('suggested')).flush(transferPage([link(), link({ id: 9, status: 'confirmed', source: 'manual' })]));
      fixture.detectChanges();
      expect(button('Confirmed (1)')).toBeDefined();
      openTab('Suggested (1)', 'suggested', [link()]);
      expect(cards().length).toBe(1);
    });

    it('Find transfers on this tab reloads the suggestions and not the pairs', () => {
      show([]);
      button('Possible misses (0)')!.click();
      fixture.detectChanges();
      http.expectOne(LIST).flush(missedPage([]));
      fixture.detectChanges();
      button('Find transfers')!.click();
      http.expectOne('/api/transfers/match').flush({ suggested: 0, sweeps: 0, cash: 0 });
      http.expectOne(url('suggested')).flush(transferPage([]));
    });
  });

  describe('find transfers', () => {
    it('asks the matcher, reports how many it added and reloads without confirming anything', () => {
      show([]);
      button('Find transfers')!.click();
      fixture.detectChanges();
      expect(button('Looking…')!.disabled).toBe(true);
      const req = http.expectOne('/api/transfers/match');
      expect(req.request.method).toBe('POST');
      req.flush({ suggested: 2, sweeps: 1, cash: 0 });
      reload([link(), link({ id: 2 }), sweepLink({ id: 3 })]);
      const live = root().querySelector('[aria-live="polite"]')?.textContent ?? '';
      expect(live).toContain('Found 3 new suggestions. Nothing is applied until you confirm it.');
      expect(cards().length).toBe(3);
    });

    it('counts the cash suggestions too', () => {
      show([]);
      button('Find transfers')!.click();
      http.expectOne('/api/transfers/match').flush({ suggested: 0, sweeps: 0, cash: 2 });
      reload([cashOutLink(), cashInLink()]);
      expect(root().querySelector('[aria-live="polite"]')?.textContent).toContain('Found 2 new suggestions.');
    });

    it('uses the singular for one cash suggestion', () => {
      show([]);
      button('Find transfers')!.click();
      http.expectOne('/api/transfers/match').flush({ suggested: 0, sweeps: 0, cash: 1 });
      reload([cashOutLink()]);
      expect(root().querySelector('[aria-live="polite"]')?.textContent).toContain('Found 1 new suggestion.');
    });

    it('says when there is nothing new', () => {
      show([]);
      button('Find transfers')!.click();
      http.expectOne('/api/transfers/match').flush({ suggested: 0, sweeps: 0, cash: 0 });
      reload([]);
      expect(root().querySelector('[aria-live="polite"]')?.textContent).toContain('No new suggestions.');
    });

    it('shows why it failed', () => {
      show([]);
      button('Find transfers')!.click();
      http.expectOne('/api/transfers/match').flush('down', { status: 0, statusText: 'Unknown' });
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('Could not reach the local API');
      expect(button('Find transfers')!.disabled).toBe(false);
    });
  });

  describe('paging', () => {
    it('shows the range and asks for the next page', () => {
      show([link()], 'suggested', [], { total: 120 });
      expect(text()).toContain('Showing 1–1 of 120');
      expect(button('Previous')!.disabled).toBe(true);
      button('Next')!.click();
      http.expectOne(url('suggested', 50)).flush(transferPage([link({ id: 9 })], { total: 120, offset: 50 }));
      fixture.detectChanges();
      expect(text()).toContain('Showing 51–51 of 120');
      expect(button('Next')!.disabled).toBe(false);
    });
  });
});

describe('Transfers page opened from a link', () => {
  let http: HttpTestingController;

  async function open(query: string) {
    TestBed.configureTestingModule({
      providers: [provideRouter([{ path: 'transfers', component: Transfers }]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    const harness = await RouterTestingHarness.create();
    await harness.navigateByUrl('/transfers' + query, Transfers);
    return harness;
  }

  afterEach(() => http.verify());

  it('opens on the tab the link names', async () => {
    const harness = await open('?status=confirmed');
    http.expectOne('/api/accounts').flush([]);
    http.expectOne(url('confirmed')).flush(transferPage([link({ status: 'confirmed' })]));
    http.expectOne(MISSES).flush(missedPage([]));
    harness.detectChanges();
    const selected = harness.routeNativeElement!.querySelector('nav.tabs [aria-pressed="true"]');
    expect(selected?.textContent).toContain('Confirmed');
  });

  it('opens on the possible misses when the link names them', async () => {
    const harness = await open('?status=misses');
    http.expectOne('/api/accounts').flush([]);
    http.expectOne(url('suggested')).flush(transferPage([]));
    http.expectOne('/api/transfers/possible-misses').flush(missedPage([missedPair()]));
    harness.detectChanges();
    expect(harness.routeNativeElement!.querySelector('nav.tabs [aria-pressed="true"]')?.textContent).toContain('Possible misses');
    expect(harness.routeNativeElement!.querySelectorAll('li.miss').length).toBe(1);
  });

  it('opens on Suggested when the link names no tab or an unknown one', async () => {
    const harness = await open('?status=bogus');
    http.expectOne('/api/accounts').flush([]);
    http.expectOne(url('suggested')).flush(transferPage([]));
    http.expectOne(MISSES).flush(missedPage([]));
    harness.detectChanges();
    expect(harness.routeNativeElement!.querySelector('nav.tabs [aria-pressed="true"]')?.textContent).toContain('Suggested');
  });
});
