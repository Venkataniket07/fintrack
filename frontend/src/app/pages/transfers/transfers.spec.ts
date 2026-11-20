import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, TestRequest, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Dialog } from '@angular/cdk/dialog';
import { provideRouter } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { Account } from '../../models/account';
import { MissedPair, TransferLink, TransferPage, TransferStatus } from '../../models/transfer';
import { InfoDialog } from '../../shared/info';
import { ResultService } from '../../shared/result-dialog';
import { Snackbar } from '../../shared/snackbar';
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
  const flat = (e: Element | null | undefined) => e?.textContent?.replace(/\s+/g, ' ').trim() ?? '';
  const chips = () => [...root().querySelectorAll<HTMLButtonElement>('.chips button')];
  const chip = (name: string) => chips().find((b) => flat(b).startsWith(name));
  const note = () => TestBed.inject(Snackbar).current()?.text;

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

  function openTab(name: string, status: TransferStatus, items: TransferLink[], counts?: Partial<TransferPage>) {
    chip(name)!.click();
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

  describe('the header', () => {
    it('has the title with an info icon, and no lede or fold of explainer text', () => {
      show([]);
      expect(flat(root().querySelector('h1'))).toBe('Transfers');
      expect(root().querySelector('.lede')).toBeNull();
      expect(root().querySelector('details')).toBeNull();
      const info = root().querySelector<HTMLButtonElement>('h1 + app-info button, .ttl app-info button')!;
      expect(info.getAttribute('aria-label')).toBe('About Transfers');
    });

    it('the info icon opens what transfers are, including how cash is suggested', () => {
      show([]);
      const open = vi.spyOn(TestBed.inject(Dialog), 'open').mockReturnValue({ closed: { subscribe: () => undefined } } as never);
      root().querySelector<HTMLButtonElement>('.ttl app-info button')!.click();
      expect(open.mock.calls[0][0]).toBe(InfoDialog);
      const data = (open.mock.calls[0][1] as { data: { steps: string[]; note: string } }).data;
      const words = [...data.steps, data.note].join(' ');
      expect(words).toContain('exactly one cash account');
      expect(words).toContain('Accounts page');
    });

    it('says when transfers were last searched for, beside Find transfers', () => {
      show([], 'suggested', [], { last_checked: '2026-10-26T09:30:00+00:00' });
      expect(flat(root().querySelector('.head-tools'))).toMatch(/^Last checked 26 Oct( 2026)? Find transfers$/);
    });

    it('says nothing about a search that has not happened yet', () => {
      show([]);
      expect(flat(root().querySelector('.head-tools'))).toBe('Find transfers');
    });

    it('has Find transfers as the one primary button of the header', () => {
      show([]);
      expect(root().querySelector('.head-tools button.primary')?.textContent?.trim()).toBe('Find transfers');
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
      expect(cards()[0].querySelector('section.leg .lbl')?.textContent).toBe('Leaves');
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
        'Confirm transfer: 10 Mar 2026 from Test Savings to Test Cash',
      );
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
      const scoreRow = (card: Element) => card.querySelector('.reasons .sum')?.textContent?.replace(/\s+/g, ' ').trim();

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
        expect(scoreRow(cards()[0])).toBe('80 Score');
        expect(total(cards()[0])).toBeUndefined();
      });

      it('shows a reason that took points away with a minus sign', () => {
        show([link({ score: 60, reasons: [
          { code: 'amount', text: 'Same amount.', points: 70 },
          { code: 'rivals', text: 'Another row fits as well.', points: -10 },
        ] })]);
        expect(points(cards()[0])).toEqual(['+70', '−10']);
        expect(scoreRow(cards()[0])).toBe('60 Score');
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
        expect(cards()[0].querySelector('.reasons .sum')).toBeNull();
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

    it('pairs the debit with the credit and shows the evidence in words', () => {
      show([link()]);
      const card = cards()[0].textContent?.replace(/\s+/g, ' ') ?? '';
      expect(card).toContain('₹2,500.00');
      expect(card).toContain('Score 80 of 100');
      expect([...cards()[0].querySelectorAll('section.leg .lbl')].map((h) => h.textContent?.trim())).toEqual([
        'Leaves',
        'Arrives',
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

    it('titles the card with the amount and the two accounts, and the score with its meter', () => {
      show([link()]);
      expect(flat(cards()[0].querySelector('.ct'))).toBe('₹2,500.00 · Test Savings to Test Current');
      expect(flat(cards()[0].querySelector('.score'))).toBe('Score 80 of 100');
      expect(cards()[0].querySelector<HTMLElement>('.meter i')!.style.width).toBe('80%');
    });

    it('names each leg by its account, bank and last four digits, then its day and channel, then its narration', () => {
      show([link({ debit: { ...link().debit, transaction: { ...link().debit.transaction!, channel: null } } })]);
      const [out, into] = [...cards()[0].querySelectorAll('section.leg')];
      expect(flat(out.querySelector('.account'))).toBe('Test Savings · HDFC ••0001');
      expect(flat(out.querySelector('.when'))).toBe('Tue 10 Mar 2026');
      expect(flat(into.querySelector('.account'))).toBe('Test Current · Indian Bank ••5530');
      expect(flat(into.querySelector('.when'))).toBe('Wed 11 Mar 2026 · UPI');
      expect(flat(out.querySelector('.narr'))).toBe('IMPS-TEST DEBIT NARRATION');
    });

    it('says only the account for a leg that has no bank or number', () => {
      show([cashOutLink()], 'suggested', [account(), account({ id: 4, kind: 'cash', bank: null, name: 'Test Cash', account_no_masked: null })]);
      expect(flat(cards()[0].querySelectorAll('section.leg .account')[1])).toBe('Test Cash');
    });

    it('has Confirm transfer and Not a transfer on each suggestion', () => {
      show([link()]);
      expect([...cards()[0].querySelectorAll('.actions button')].map((b) => flat(b))).toEqual([
        'Confirm transfer',
        'Not a transfer',
      ]);
    });

    it('names the transfer on each button, so a screen reader can tell them apart', () => {
      show([link()]);
      const confirm = root().querySelector('button.primary[aria-label^="Confirm"]');
      expect(confirm?.getAttribute('aria-label')).toBe(
        'Confirm transfer: 10 Mar 2026 from Test Savings to Test Current',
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
      button('Confirm transfer')!.click();
      fixture.detectChanges();
      expect(button('Confirm transfer')!.disabled).toBe(true);
      const req = http.expectOne('/api/transfers/1/confirm');
      expect(req.request.method).toBe('POST');
      req.flush(link({ status: 'confirmed' }));
      reload([]);
      expect(note()).toContain('Confirmed. It is now left out');
      expect(cards().length).toBe(0);

      TestBed.inject(Snackbar).undo();
      const undo = http.expectOne('/api/transfers/1/unlink');
      expect(undo.request.method).toBe('POST');
      undo.flush({ link: link() });
      reload([link()]);
      expect(note()).toContain('Back to suggestions.');
      expect(cards().length).toBe(1);
    });

    it('can still be undone from the small note after the page is gone', async () => {
      show([link()]);
      button('Confirm transfer')!.click();
      http.expectOne('/api/transfers/1/confirm').flush(link({ status: 'confirmed' }));
      reload([]);
      fixture.destroy();
      TestBed.inject(Snackbar).undo();
      http.expectOne('/api/transfers/1/unlink').flush({ link: link() });
      http.expectOne(url('suggested')).flush(transferPage([link()]));
      await new Promise((r) => setTimeout(r));
      expect(note()).toContain('Back to suggestions.');
    });

    it('reject posts, says it will not come back, and undo restores it', () => {
      show([link()]);
      button('Not a transfer')!.click();
      http.expectOne('/api/transfers/1/reject').flush(link({ status: 'rejected' }));
      reload([]);
      expect(note()).toContain('It will not be suggested again.');

      TestBed.inject(Snackbar).undo();
      http.expectOne('/api/transfers/1/restore').flush(link());
      reload([link()]);
      expect(cards().length).toBe(1);
    });

    it('moves the focus to the list heading once the card is gone', async () => {
      show([link()]);
      button('Confirm transfer')!.click();
      http.expectOne('/api/transfers/1/confirm').flush(link({ status: 'confirmed' }));
      reload([]);
      await fixture.whenStable();
      expect(document.activeElement).toBe(root().querySelector('[data-list-heading]'));
    });

    it('shows a refusal beside the card and reloads when the list was out of date', () => {
      show([link()]);
      button('Confirm transfer')!.click();
      refuse(http.expectOne('/api/transfers/1/confirm'), 'not_suggested', 'That transfer is no longer a suggestion.');
      expect(cards()[0].querySelector('[role="alert"]')?.textContent).toContain('no longer a suggestion');
      reload([]);
      expect(button('Confirm transfer')).toBeUndefined();
    });

    it('keeps the card and enables the buttons again after a failure that changes nothing', () => {
      show([link()]);
      button('Not a transfer')!.click();
      refuse(http.expectOne('/api/transfers/1/reject'), 'failed', 'That did not work. Try again.', 500);
      expect(cards().length).toBe(1);
      expect(button('Not a transfer')!.disabled).toBe(false);
    });
  });

  describe('the confirmed and rejected lists', () => {
    it('lists the confirmed with who confirmed them, and unlink returns a matcher link to the suggestions', () => {
      show([link()]);
      openTab('Confirmed', 'confirmed', [link({ status: 'confirmed', decided_at: '2026-03-12T09:00:00+00:00' })]);
      expect(text()).toContain('Confirmed transfers');
      expect(text()).toContain('Confirmed on 12 Mar 2026');
      expect(button('Confirm transfer')).toBeUndefined();

      button('Unlink')!.click();
      http.expectOne('/api/transfers/1/unlink').flush({ link: link() });
      reload([], 'confirmed');
      expect(note()).toContain('It is a suggestion again.');
    });

    it('says a link made by hand is removed when it is unlinked', () => {
      show([]);
      openTab('Confirmed', 'confirmed', [link({ status: 'confirmed', source: 'manual', score: null, decided_at: '2026-03-12T09:00:00+00:00' })]);
      expect(text()).toContain('Linked by you');
      expect(text()).not.toContain('Match strength');
      button('Unlink')!.click();
      http.expectOne('/api/transfers/1/unlink').flush({ link: null });
      reload([], 'confirmed');
      expect(note()).toContain('Unlinked and removed.');
    });

    it('restores a rejected suggestion', () => {
      show([]);
      openTab('Rejected', 'rejected', [link({ status: 'rejected', decided_at: '2026-03-12T09:00:00+00:00' })]);
      expect(text()).toContain('Rejected suggestions');
      expect(text()).toContain('Rejected on 12 Mar 2026');
      button('Restore')!.click();
      http.expectOne('/api/transfers/1/restore').flush(link());
      reload([], 'rejected');
      expect(note()).toContain('Restored.');
    });

    it('says what to do when nothing is confirmed or rejected', () => {
      show([]);
      openTab('Confirmed', 'confirmed', []);
      expect(text()).toContain('No confirmed transfers');
      expect(button('Show suggestions')).toBeDefined();
      openTab('Rejected', 'rejected', []);
      expect(text()).toContain('Nothing rejected');
    });

    it('shows how many are suggested on that chip, none on the others, and marks the one shown', () => {
      show([link(), link({ id: 5 })]);
      expect(chips().map((b) => flat(b))).toEqual(['Suggested 2', 'Possible misses', 'Confirmed', 'Rejected']);
      expect(chip('Suggested')!.getAttribute('aria-pressed')).toBe('true');
      expect(chip('Confirmed')!.getAttribute('aria-pressed')).toBe('false');
    });

    it('is a group of chips like the other lists, not a bar of boxed tabs', () => {
      show([]);
      expect(root().querySelector('.chips')?.getAttribute('role')).toBe('group');
      expect(chips().every((b) => b.classList.contains('chip'))).toBe(true);
    });
  });

  describe('possible misses', () => {
    const LIST = '/api/transfers/possible-misses';

    const tabs = () => chips().map((b) => flat(b));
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
      expect(tabs()).toEqual(['Suggested', 'Possible misses', 'Confirmed', 'Rejected']);
    });

    it('counts the open pairs on the tab before it is opened', () => {
      show([], 'suggested', [], {}, pairs(3));
      expect(tabs()[1]).toBe('Possible misses · 3');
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
      chip('Possible misses')!.click();
      fixture.detectChanges();
      expect(tabs()[1]).toBe('Possible misses · 2');
      http.expectOne(MISSES).flush(missedPage(pairs(2)));
      fixture.detectChanges();
      button('No')!.click();
      http.expectOne('/api/transfers/possible-misses/answer').flush({ link: null, answered: 1 });
      http.expectOne(MISSES).flush(missedPage(pairs(2).slice(1), { answered: 1 }));
      http.expectOne(url('suggested')).flush(transferPage([])); // an answer refreshes the other tabs' counts
      fixture.detectChanges();
      expect(tabs()[1]).toBe('Possible misses · 1');
    });

    it('opens the pairs without asking for another page of links', () => {
      show([link()]);
      chip('Possible misses')!.click();
      fixture.detectChanges();
      http.expectOne(LIST).flush(missedPage([missedPair()]));
      fixture.detectChanges();
      expect(chip('Possible misses')!.getAttribute('aria-pressed')).toBe('true');
      expect(root().querySelectorAll('li.miss').length).toBe(1);
      expect(root().querySelector('li.link')).toBeNull();
    });

    it('a Yes refreshes the counts, and going back to Suggested loads the links again', () => {
      show([link()]);
      chip('Possible misses')!.click();
      fixture.detectChanges();
      http.expectOne(LIST).flush(missedPage([missedPair()]));
      fixture.detectChanges();
      button('Yes, link')!.click();
      http.expectOne('/api/transfers/possible-misses/answer').flush({ link: link({ status: 'confirmed', source: 'manual' }), answered: 1 });
      http.expectOne(LIST).flush(missedPage([], { answered: 1 }));
      http.expectOne(url('suggested')).flush(transferPage([link(), link({ id: 9, status: 'confirmed', source: 'manual' })]));
      fixture.detectChanges();
      expect(chip('Confirmed')).toBeDefined();
      openTab('Suggested', 'suggested', [link()]);
      expect(cards().length).toBe(1);
    });

    it('offers Find transfers in the empty state as a second action, so the view has one primary button', () => {
      show([]);
      const empty = root().querySelector('app-empty-state button');
      expect(empty?.textContent?.trim()).toBe('Find transfers');
      expect(empty?.classList.contains('secondary')).toBe(true);
      expect(root().querySelectorAll('button.primary').length).toBe(1);
    });

    it('Find transfers on this tab reloads the suggestions and not the pairs', () => {
      show([]);
      chip('Possible misses')!.click();
      fixture.detectChanges();
      http.expectOne(LIST).flush(missedPage([]));
      fixture.detectChanges();
      button('Find transfers')!.click();
      http.expectOne('/api/transfers/match').flush({ suggested: 0, sweeps: 0, cash: 0 });
      http.expectOne(url('suggested')).flush(transferPage([]));
    });
  });

  describe('find transfers', () => {
    let result: ReturnType<typeof vi.spyOn>;

    beforeEach(() => {
      result = vi.spyOn(TestBed.inject(ResultService), 'show').mockImplementation(() => undefined);
    });

    const shown = () => result.mock.calls[0][0] as { found: boolean; title: string; body: string };

    it('asks the matcher, says in a popup how many it added and reloads without confirming anything', () => {
      show([]);
      button('Find transfers')!.click();
      fixture.detectChanges();
      expect(button('Looking…')!.disabled).toBe(true);
      const req = http.expectOne('/api/transfers/match');
      expect(req.request.method).toBe('POST');
      req.flush({ suggested: 2, sweeps: 1, cash: 0 });
      reload([link(), link({ id: 2 }), sweepLink({ id: 3 })]);
      expect(shown().found).toBe(true);
      expect(shown().title).toBe('3 new transfers suggested');
      expect(shown().body).toContain('Nothing counts as a transfer until you confirm it.');
      expect(cards().length).toBe(3);
    });

    it('counts the cash suggestions too', () => {
      show([]);
      button('Find transfers')!.click();
      http.expectOne('/api/transfers/match').flush({ suggested: 0, sweeps: 0, cash: 2 });
      reload([cashOutLink(), cashInLink()]);
      expect(shown().title).toBe('2 new transfers suggested');
    });

    it('uses the singular for one', () => {
      show([]);
      button('Find transfers')!.click();
      http.expectOne('/api/transfers/match').flush({ suggested: 0, sweeps: 0, cash: 1 });
      reload([cashOutLink()]);
      expect(shown().title).toBe('1 new transfer suggested');
    });

    it('says when there is nothing new', () => {
      show([]);
      button('Find transfers')!.click();
      http.expectOne('/api/transfers/match').flush({ suggested: 0, sweeps: 0, cash: 0 });
      reload([]);
      expect(shown().found).toBe(false);
      expect(shown().title).toBe('No new transfers found');
    });

    it('shows the Suggested chip after a search that found something, wherever you were', () => {
      show([]);
      openTab('Confirmed', 'confirmed', []);
      button('Find transfers')!.click();
      http.expectOne('/api/transfers/match').flush({ suggested: 1, sweeps: 0, cash: 0 });
      http.expectOne(url('suggested')).flush(transferPage([link()]));
      fixture.detectChanges();
      expect(chip('Suggested')!.getAttribute('aria-pressed')).toBe('true');
      expect(cards().length).toBe(1);
    });

    it('shows why it failed, and says nothing in a popup', () => {
      show([]);
      button('Find transfers')!.click();
      http.expectOne('/api/transfers/match').flush('down', { status: 0, statusText: 'Unknown' });
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('Could not reach the local API');
      expect(button('Find transfers')!.disabled).toBe(false);
      expect(result).not.toHaveBeenCalled();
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
    const selected = harness.routeNativeElement!.querySelector('.chips [aria-pressed="true"]');
    expect(selected?.textContent).toContain('Confirmed');
  });

  it('opens on the possible misses when the link names them', async () => {
    const harness = await open('?status=misses');
    http.expectOne('/api/accounts').flush([]);
    http.expectOne(url('suggested')).flush(transferPage([]));
    http.expectOne('/api/transfers/possible-misses').flush(missedPage([missedPair()]));
    harness.detectChanges();
    expect(harness.routeNativeElement!.querySelector('.chips [aria-pressed="true"]')?.textContent).toContain('Possible misses');
    expect(harness.routeNativeElement!.querySelectorAll('li.miss').length).toBe(1);
  });

  it('opens on Suggested when the link names no tab or an unknown one', async () => {
    const harness = await open('?status=bogus');
    http.expectOne('/api/accounts').flush([]);
    http.expectOne(url('suggested')).flush(transferPage([]));
    http.expectOne(MISSES).flush(missedPage([]));
    harness.detectChanges();
    expect(harness.routeNativeElement!.querySelector('.chips [aria-pressed="true"]')?.textContent).toContain('Suggested');
  });
});
