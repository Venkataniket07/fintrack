import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { AccountsService } from '../../accounts.service';
import { Account } from '../../models/account';
import { AccountCoverage, CoverageGap } from '../../models/history';
import { OwnPayee } from '../../models/transfer';
import { Snackbar } from '../../shared/snackbar';
import { account } from '../../testing/account-fixture';
import { buttonIn, flat, tick } from '../../testing/dialog-helpers';
import { ownPayee } from '../../testing/transfer-fixture';
import { Accounts } from './accounts';
import { ImportLauncher } from '../../shared/open-import';

describe('Accounts page', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<Accounts>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [Accounts],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(Accounts);
    fixture.detectChanges();
  });

  afterEach(() => {
    TestBed.inject(Dialog).closeAll();
    http.verify();
  });

  const root = () => fixture.nativeElement as HTMLElement;
  const text = () => root().textContent?.replace(/\s+/g, ' ') ?? '';
  const button = (label: string) => buttonIn(root(), label);
  const bar = () => TestBed.inject(Snackbar);
  const rows = () => [...root().querySelectorAll<HTMLElement>('.acc')];
  const card = (title: string) =>
    [...root().querySelectorAll<HTMLElement>('section.card')].find((c) => flat(c.querySelector('h2')) === title)!;
  const accountsSection = () => root().querySelector<HTMLElement>('.accounts')!;
  // The label and value pairs of one account card; the coverage drawing is not part of the value.
  const pairs = (i: number) =>
    Object.fromEntries(
      [...rows()[i].querySelectorAll('dl > div')].map((d) => [flat(d.querySelector('dt')), flat(d.querySelector('.val'))]),
    );
  // The add and edit form is a popup on the page body.
  const popup = () => document.querySelector('app-account-dialog') as HTMLElement | null;

  function show(accounts: Account[], payees: OwnPayee[] = [], coverage: AccountCoverage[] = []) {
    http.expectOne('/api/accounts').flush(accounts);
    fixture.detectChanges();
    for (const r of http.match('/api/imports/coverage')) r.flush(coverage);
    for (const r of http.match('/api/transfers/own-payees')) r.flush({ items: payees });
    for (const r of http.match('/api/people/mine')) r.flush({ items: [] });
    for (const r of http.match('/api/parties')) r.flush({ items: [] });
    fixture.detectChanges();
  }

  const suggested = () => account({ id: 1, holder_name: 'Test User One', holder_name_status: 'suggested' });

  describe('the page', () => {
    it('has a title with an info button, and one primary action, in place of a lede', () => {
      show([account()]);
      expect(root().querySelector('h1')?.textContent).toBe('Accounts');
      expect(root().querySelector('.lede')).toBeNull();
      expect(root().querySelector('app-info button')?.getAttribute('aria-label')).toBe('About Accounts');
      expect(root().querySelectorAll('button.primary').length).toBe(1);
      expect(button('Add an account')).toBeDefined();
    });

    it('says what the page is for in the info popup', () => {
      show([account()]);
      root().querySelector<HTMLButtonElement>('app-info button')!.click();
      tick();
      expect(document.querySelector('.cdk-overlay-container')?.textContent).toContain('payees you say are you');
    });
  });

  describe('states', () => {
    it('says it is loading while the request is out', () => {
      expect(root().querySelector('[role="status"]')?.textContent).toContain('Loading accounts');
      http.expectOne('/api/accounts').flush([]);
    });

    it('says what to do when there are no accounts', () => {
      show([]);
      expect(text()).toContain('No accounts yet');
      const opens = vi.spyOn(TestBed.inject(ImportLauncher), 'open').mockResolvedValue();
      [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === 'Import a statement')!.click();
      expect(opens).toHaveBeenCalled();
      expect(root().querySelector('.acc')).toBeNull();
      expect(text()).not.toContain('Is this payee you?');
    });

    it('shows a plain error with a working retry', () => {
      http.expectOne('/api/accounts').flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('Could not load accounts');
      button('Retry')!.click();
      show([account()]);
      expect(root().querySelector('[role="alert"]')).toBeNull();
      expect(text()).toContain('Test Savings');
    });

    it('offers nothing to add while the list is loading or failed', () => {
      expect(button('Add an account')).toBeUndefined();
      http.expectOne('/api/accounts').flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(button('Add an account')).toBeUndefined();
    });

    it('offers to add an account when there are none yet', () => {
      show([]);
      expect(button('Add an account')).toBeDefined();
    });
  });

  describe('the accounts', () => {
    it('are a card each: a circle, the name with bank and last four digits, the balance, the facts and two buttons', () => {
      show([
        account({ id: 1, name: 'Test Savings', bank: 'HDFC', account_no_masked: 'XXXX0001' }),
        account({ id: 2, kind: 'credit_card', name: 'Test Card', bank: null, account_no_masked: null }),
      ]);
      expect(flat(accountsSection().querySelector('.meta'))).toBe('2 accounts');
      expect(rows().length).toBe(2);
      expect(flat(rows()[0].querySelector('.av'))).toBe('TS');
      expect(flat(rows()[0].querySelector('.rt'))).toBe('Test Savings · HDFC ••0001');
      expect(flat(rows()[0].querySelector('.bal'))).toBe('No balance recorded');
      expect(pairs(0)).toEqual({ Type: 'Savings', Statements: 'No statement dates' });
      expect(flat(rows()[1].querySelector('.rt'))).toBe('Test Card');
      expect(pairs(1)['Type']).toBe('Credit card');
      expect(flat(rows()[0].querySelector('.actions'))).toBe('Import statement Edit');
    });

    it('counts one account in the singular', () => {
      show([account()]);
      expect(flat(accountsSection().querySelector('.meta'))).toBe('1 account');
    });

    it('opens the Import popup for the account, naming it', () => {
      show([account({ name: 'Test Savings' })]);
      const opens = vi.spyOn(TestBed.inject(ImportLauncher), 'open').mockResolvedValue();
      const button = rows()[0].querySelector<HTMLButtonElement>('.actions button')!;
      expect(button.getAttribute('aria-label')).toBe('Import statement for Test Savings');
      button.click();
      expect(opens).toHaveBeenCalledWith(button, 1);
    });

    it('show the last balance with its date', () => {
      show([account({ snapshot: { snapshot_date: '2026-03-31', balance_paise: 33_535_000, source: 'statement_header' } })]);
      expect(flat(rows()[0].querySelector('.bal'))).toBe('₹3,35,350.00 as of 31 Mar 2026');
    });

    it('do not invent a balance when none was recorded', () => {
      show([account()]);
      expect(flat(rows()[0].querySelector('.bal'))).toBe('No balance recorded');
      expect(rows()[0].textContent).not.toContain('₹');
    });

    it('write a negative balance as an amount followed by Dr', () => {
      show([account({ kind: 'credit_card', snapshot: { snapshot_date: '2026-03-31', balance_paise: -15_000, source: 'manual' } })]);
      expect(flat(rows()[0].querySelector('.bal'))).toBe('₹150.00 Dr as of 31 Mar 2026');
      expect(text()).not.toContain('−');
    });

    it('show a zero balance as a balance', () => {
      show([account({ snapshot: { snapshot_date: '2026-03-31', balance_paise: 0, source: 'manual' } })]);
      expect(flat(rows()[0].querySelector('.bal'))).toContain('₹0.00');
      expect(text()).not.toContain('No balance recorded');
    });

    it('name the savings account a deposit is swept from', () => {
      show([
        account({ id: 1, name: 'Test SBI Savings', bank: 'SBI' }),
        account({
          id: 2,
          kind: 'deposit',
          name: 'Test SBI MOD',
          bank: 'SBI',
          parent_account_id: 1,
          snapshot: { snapshot_date: '2026-10-21', balance_paise: 32_000_000, source: 'statement_header' },
        }),
      ]);
      expect(flat(rows()[1].querySelector('.bal'))).toBe('₹3,20,000.00 as of 21 Oct 2026');
      expect(pairs(1)['Sweeps from']).toBe('Test SBI Savings');
    });
  });

  describe('statement coverage', () => {
    const st = { period_from: '2026-01-01', period_to: '2026-01-10', balance_check: 'pass' as const, behind: false };
    const gap = (period_from: string, period_to: string): CoverageGap =>
      ({ period_from, period_to, days: 0, closing_paise: 1, opening_paise: 2, balances_match: false });
    const cover = (ranges: [string, string][], gaps: CoverageGap[] = []): AccountCoverage => ({
      account_id: 1,
      account_name: 'Test Savings',
      bank: 'HDFC',
      imports: ranges.length,
      ranges: ranges.map(([period_from, period_to]) => ({ period_from, period_to })),
      gaps,
      jumps: [],
    });
    const bar = () => rows()[0].querySelector<HTMLElement>('.track');
    const note = () => flat(rows()[0].querySelector('.cov-note'));

    it('draws one bar over the dates the statements cover, and says nothing is missing', () => {
      show([account({ statements: st })], [], [cover([['2026-01-01', '2026-01-10']])]);
      expect(bar()!.getAttribute('aria-label')).toBe('Test Savings: a statement for 10 of 10 days');
      expect([...bar()!.querySelectorAll('i')].map((i) => [i.style.left, i.style.width])).toEqual([['0%', '100%']]);
      expect(note()).toBe('No days missing');
    });

    it('leaves the missing days out of the bar and names every gap, a single day once', () => {
      const ranges: [string, string][] = [['2026-01-01', '2026-01-02'], ['2026-01-06', '2026-01-07'], ['2026-01-09', '2026-01-10']];
      const gaps = [gap('2026-01-03', '2026-01-05'), gap('2026-01-08', '2026-01-08')];
      show([account({ statements: st })], [], [cover(ranges, gaps)]);
      expect(bar()!.getAttribute('aria-label')).toBe('Test Savings: a statement for 6 of 10 days');
      expect([...bar()!.querySelectorAll('i')].map((i) => [i.style.left, i.style.width])).toEqual([
        ['0%', '20%'],
        ['50%', '20%'],
        ['80%', '20%'],
      ]);
      expect(note()).toBe('No statement: 03 Jan 2026 to 05 Jan 2026; 08 Jan 2026');
    });

    it('says so, and claims nothing, when coverage could not be read', () => {
      http.expectOne('/api/accounts').flush([account({ statements: st })]);
      fixture.detectChanges();
      http.expectOne('/api/imports/coverage').flush('down', { status: 500, statusText: 'Server Error' });
      for (const r of http.match((q) => q.url.startsWith('/api/'))) r.flush({ items: [] });
      fixture.detectChanges();
      expect(bar()).toBeNull();
      expect(note()).toBe('Missing days could not be checked');
      expect(pairs(0)['Statements']).toContain('01 Jan 2026 to 10 Jan 2026');
    });

    it('reads coverage again when the accounts are loaded again, as after an import', () => {
      show([account({ statements: st })], [], [cover([['2026-01-01', '2026-01-10']])]);
      TestBed.inject(AccountsService).load();
      fixture.detectChanges();
      show([account({ statements: st })], [], [cover([['2026-01-01', '2026-01-02']])]);
      expect(bar()!.getAttribute('aria-label')).toBe('Test Savings: a statement for 2 of 2 days');
    });
  });

  describe('what the statements say', () => {
    const st = (over = {}) => ({ period_from: '2025-11-01', period_to: '2026-10-27', balance_check: 'pass' as const, behind: false, ...over });
    const pill = () => rows()[0].querySelector<HTMLElement>('.pill');

    it('names the dates the statements cover', () => {
      show([account({ statements: st() })]);
      expect(pairs(0)['Statements']).toBe('01 Nov 2025 to 27 Oct 2026');
    });

    it('says the balance matches when every check passed and the account is up to date', () => {
      show([account({ statements: st() })]);
      expect(flat(pill())).toBe('Balance matches');
      expect(pill()?.getAttribute('data-tone')).toBe('good');
    });

    it('says there is no statement after the last date when the account is behind, and not that the balance matches', () => {
      show([account({ statements: st({ period_to: '2026-09-30', behind: true }) })]);
      expect(flat(pill())).toBe('No statement after 30 Sep 2026');
      expect(pill()?.getAttribute('data-tone')).toBe('quiet');
      expect(rows()[0].querySelectorAll('.pill').length).toBe(1);
    });

    it('says a failed check even when the account is behind', () => {
      show([account({ statements: st({ balance_check: 'fail', behind: true }) })]);
      expect(flat(pill())).toBe('Balance check failed');
      expect(pill()?.getAttribute('data-tone')).toBe('bad');
    });

    it('says breaks the user accepted are not a match', () => {
      show([account({ statements: st({ balance_check: 'accepted' }) })]);
      expect(flat(pill())).toBe('Balance breaks accepted');
    });

    it('says nothing when a check was not run, or when there is no statement', () => {
      show([account({ id: 1, statements: st({ balance_check: 'not_run' }) }), account({ id: 2 })]);
      expect(rows()[0].querySelector('.pill')).toBeNull();
      expect(rows()[1].querySelector('.pill')).toBeNull();
      expect(pairs(1)['Statements']).toBe('No statement dates');
    });
  });

  describe('add and edit', () => {
    const control = (label: string) => {
      const id = [...document.querySelectorAll('label')].find((l) => l.textContent?.trim() === label)?.htmlFor;
      return document.querySelector<HTMLInputElement | HTMLSelectElement>(`#${id}`)!;
    };

    function type(label: string, value: string) {
      const el = control(label);
      el.value = value;
      el.dispatchEvent(new Event(el instanceof HTMLSelectElement ? 'change' : 'input'));
      tick();
    }

    function send() {
      popup()!.querySelector('form')!.dispatchEvent(new Event('submit', { cancelable: true }));
      tick();
    }

    function addPopup() {
      button('Add an account')!.click();
      tick();
    }

    it('shows no form until asked, and Add an account opens it as a popup with its own title', () => {
      show([account()]);
      expect(popup()).toBeNull();
      addPopup();
      expect(popup()).not.toBeNull();
      expect(flat(popup()!.querySelector('h2'))).toBe('Add an account');
      expect(root().querySelector('form')).toBeNull();
    });

    it('creates the account, closes the popup, lists it and says so in the note', () => {
      show([account()]);
      addPopup();
      type('Name', 'Test Savings Two');
      type('Bank', 'HDFC');
      send();
      const req = http.expectOne('/api/accounts');
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual({
        kind: 'savings',
        name: 'Test Savings Two',
        bank: 'HDFC',
        account_no_masked: null,
        parent_account_id: null,
      });
      req.flush(account({ id: 2, name: 'Test Savings Two' }), { status: 201, statusText: 'Created' });
      tick();
      fixture.detectChanges();
      expect(popup()).toBeNull();
      expect(rows().length).toBe(2);
      expect(bar().current()?.text).toBe('Added Test Savings Two.');
    });

    it('keeps the popup open with the server reason when the create is refused', () => {
      show([account()]);
      addPopup();
      type('Name', 'Test Deposit');
      send();
      http.expectOne('/api/accounts').flush({ detail: 'parent account not found' }, { status: 400, statusText: 'Bad Request' });
      tick();
      expect(popup()).not.toBeNull();
      expect(popup()!.querySelector('[role="alert"]')?.textContent).toContain('parent account not found');
      expect(control('Name').value).toBe('Test Deposit');
      expect(buttonIn(popup()!, 'Create account')!.disabled).toBe(false);
    });

    it('sends nothing for a blank name', () => {
      show([account()]);
      addPopup();
      send();
      http.expectNone('/api/accounts');
    });

    it('Cancel closes the popup without sending, and gives the focus back to the button', async () => {
      show([account()]);
      const add = button('Add an account')!;
      add.focus();
      add.click();
      tick();
      buttonIn(popup()!, 'Cancel')!.click();
      tick();
      await fixture.whenStable();
      expect(popup()).toBeNull();
      expect(document.activeElement).toBe(add);
    });

    it('Edit opens the popup on that account, with its name and a fixed type', () => {
      show([account({ id: 1, name: 'Test Savings' }), account({ id: 2, name: 'Test Savings Two' })]);
      root().querySelector<HTMLButtonElement>('button[aria-label="Edit Test Savings Two"]')!.click();
      tick();
      expect(flat(popup()!.querySelector('h2'))).toBe('Edit Test Savings Two');
      expect(control('Name').value).toBe('Test Savings Two');
      expect([...popup()!.querySelectorAll('label')].some((l) => l.textContent?.trim() === 'Type')).toBe(false);
    });

    it('saves an edit with a PATCH, shows the new name and says so', () => {
      show([account({ id: 1, name: 'Test Savings' })]);
      root().querySelector<HTMLButtonElement>('button[aria-label="Edit Test Savings"]')!.click();
      tick();
      type('Name', 'Test Renamed');
      send();
      const req = http.expectOne('/api/accounts/1');
      expect(req.request.method).toBe('PATCH');
      expect(req.request.body).toEqual({ name: 'Test Renamed', account_no_masked: 'XXXX0001', parent_account_id: null });
      req.flush(account({ id: 1, name: 'Test Renamed' }));
      tick();
      fixture.detectChanges();
      expect(popup()).toBeNull();
      expect(text()).toContain('Test Renamed');
      expect(bar().current()?.text).toBe('Saved Test Renamed.');
    });

    it('says a save again when the same words come twice', () => {
      show([account({ id: 1, name: 'Test Savings' })]);
      const values = { kind: 'savings', name: 'Test Savings', bank: 'HDFC', account_no_masked: null, parent_account_id: null } as const;
      for (let i = 0; i < 2; i++) {
        bar().current.set(null);
        TestBed.inject(AccountsService).update(1, values).subscribe();
        http.expectOne('/api/accounts/1').flush(account({ id: 1, name: 'Test Savings' }));
        TestBed.tick();
        expect(bar().current()?.text).toBe('Saved Test Savings.');
      }
    });

    it('does not say an old save again when the page is opened later', () => {
      show([account({ id: 1, name: 'Test Savings' })]);
      const values = { kind: 'savings', name: 'Test Savings', bank: 'HDFC', account_no_masked: null, parent_account_id: null } as const;
      TestBed.inject(AccountsService).update(1, values).subscribe();
      http.expectOne('/api/accounts/1').flush(account({ id: 1, name: 'Test Savings' }));
      TestBed.tick();
      bar().current.set(null);
      fixture.destroy();

      fixture = TestBed.createComponent(Accounts);
      fixture.detectChanges();
      TestBed.tick();
      http.expectOne('/api/accounts').flush([account()]);
      expect(bar().current()).toBeNull();
    });
  });

  describe('Track cash', () => {
    const cash = (id = 2, name = 'Test Cash') => account({ id, kind: 'cash', bank: null, name, account_no_masked: null });
    const control = (label: string) => {
      const id = [...document.querySelectorAll('label')].find((l) => l.textContent?.trim() === label)?.htmlFor;
      return document.querySelector<HTMLInputElement | HTMLSelectElement>(`#${id}`)!;
    };

    it('offers to add a cash account when there are accounts but none is cash', () => {
      show([account()]);
      const c = card('Track cash');
      expect(flat(c.querySelector('.meta'))).toBe('No cash account');
      expect(flat(c)).toContain('No cash account yet');
      // The explanation is behind the info icon, not on the card.
      expect(flat(c)).not.toContain('exactly one cash account');
      expect(c.querySelector('button[aria-label="About Track cash"]')).not.toBeNull();
      expect(buttonIn(c, 'Add a cash account')).toBeDefined();
    });

    it('opens the popup on the Cash type, with no bank, and sends nothing until saved', () => {
      show([account()]);
      buttonIn(card('Track cash'), 'Add a cash account')!.click();
      tick();
      expect(flat(popup()!.querySelector('h2'))).toBe('Add an account');
      expect((control('Type') as HTMLSelectElement).value).toBe('cash');
      expect([...popup()!.querySelectorAll('label')].some((l) => l.textContent?.trim().startsWith('Bank'))).toBe(false);
      http.expectNone('/api/accounts');
    });

    it('creates it as a cash account through the same form, and the offer turns into a note', () => {
      show([account()]);
      buttonIn(card('Track cash'), 'Add a cash account')!.click();
      tick();
      const name = control('Name');
      name.value = 'Wallet';
      name.dispatchEvent(new Event('input'));
      popup()!.querySelector('form')!.dispatchEvent(new Event('submit', { cancelable: true }));
      const req = http.expectOne('/api/accounts');
      expect(req.request.body).toEqual({ kind: 'cash', name: 'Wallet', bank: null, account_no_masked: null, parent_account_id: null });
      req.flush(cash(2, 'Wallet'), { status: 201, statusText: 'Created' });
      tick();
      fixture.detectChanges();
      expect(popup()).toBeNull();
      expect(flat(card('Track cash').querySelector('.meta'))).toBe('1 cash account');
      expect(buttonIn(card('Track cash'), 'Add a cash account')).toBeUndefined();
    });

    it('the plain Add an account button still starts on the first kind', () => {
      show([account()]);
      button('Add an account')!.click();
      tick();
      expect((control('Type') as HTMLSelectElement).value).toBe('savings');
    });

    it('says what feeds the one cash account, with no button to add another', () => {
      show([account(), cash()]);
      const c = flat(card('Track cash'));
      expect(c).toContain('1 cash account');
      expect(c).toContain('ATM withdrawals and cash deposits are suggested as money moving to and from Test Cash');
      expect(c).toContain('Transfers page');
    });

    it('lists a cash account like any other, with no balance invented', () => {
      show([account(), cash()]);
      expect(flat(rows()[1].querySelector('.rt'))).toBe('Test Cash');
      expect(pairs(1)).toEqual({ Type: 'Cash' });
      expect(flat(rows()[1].querySelector('.bal'))).toBe('No balance recorded');
    });

    it('says nothing is suggested while there is more than one cash account', () => {
      show([account(), cash(2, 'Test Cash One'), cash(3, 'Test Cash Two')]);
      const c = flat(card('Track cash'));
      expect(c).toContain('2 cash accounts');
      expect(c).toContain('You have 2 cash accounts.');
      expect(c).toContain('are not suggested');
      expect(buttonIn(card('Track cash'), 'Add a cash account')).toBeUndefined();
    });
  });

  describe('Is this your name?', () => {
    const asked = () => card('Is this your name?');
    const yes = () => buttonIn(asked(), 'Yes, that’s me')!;
    const no = () => buttonIn(asked(), 'No')!;

    const headings = () => [...root().querySelectorAll('h2')].map((h) => flat(h));

    it('comes first while a name is waiting, and stays there after the answer', () => {
      show([suggested()]);
      expect(headings()[0]).toBe('Is this your name?');
      yes().click();
      http.expectOne('/api/accounts/1/own-name/confirm').flush({ ...suggested(), holder_name_status: 'confirmed' });
      fixture.detectChanges();
      expect(headings()[0]).toBe('Is this your name?');
    });

    it('comes after the accounts when nothing is waiting', () => {
      show([account()]);
      expect(headings().slice(0, 2)).toEqual(['Your accounts', 'Is this your name?']);
    });

    it('asks with the reason, by account, and sends nothing by itself', () => {
      show([suggested()]);
      expect(flat(asked().querySelector('.meta'))).toBe('1 to answer');
      expect(flat(asked().querySelector('.pn'))).toBe('Test Savings · HDFC ••0001');
      expect(flat(asked().querySelector('.s'))).toBe('The statement is in the name Test User One');
      expect(flat(asked())).toContain('Nothing is linked without your say-so');
      http.expectNone('/api/accounts/1/own-name/confirm');
      http.expectNone('/api/accounts/1/own-name/reject');
    });

    it('counts the questions', () => {
      show([suggested(), account({ id: 2, name: 'Test Two', holder_name: 'Test User One', holder_name_status: 'suggested' })]);
      expect(flat(asked().querySelector('.meta'))).toBe('2 to answer');
      expect(asked().querySelectorAll('.mini').length).toBe(2);
    });

    it('has separate yes and no buttons tied to the question', () => {
      show([suggested()]);
      for (const b of [yes(), no()]) {
        expect(root().querySelector(`#${b.getAttribute('aria-describedby')}`)?.textContent).toContain('Test User One');
      }
    });

    it('confirms on click, then drops the question, counts none and says so in the note', () => {
      show([suggested()]);
      yes().click();
      fixture.detectChanges();
      expect(yes().disabled).toBe(true); // no double click while saving
      http.expectOne('/api/accounts/1/own-name/confirm').flush({ ...suggested(), holder_name_status: 'confirmed' });
      fixture.detectChanges();
      expect(asked().querySelectorAll('.mini').length).toBe(0);
      expect(flat(asked().querySelector('.meta'))).toBe('None to answer');
      expect(flat(asked())).toContain('No suggestions');
      expect(bar().current()?.text).toBe('Saved “Test User One” as your own name.');
    });

    it('rejects on click and says nothing was saved', () => {
      show([suggested()]);
      no().click();
      http.expectOne('/api/accounts/1/own-name/reject').flush({ ...suggested(), holder_name_status: 'rejected' });
      fixture.detectChanges();
      expect(asked().querySelectorAll('.mini').length).toBe(0);
      expect(bar().current()?.text).toContain('Not saved.');
    });

    it('keeps the question and shows why when the name cannot be saved', () => {
      show([suggested()]);
      yes().click();
      http
        .expectOne('/api/accounts/1/own-name/confirm')
        .flush({ detail: 'name alias already belongs to another party' }, { status: 409, statusText: 'Conflict' });
      fixture.detectChanges();
      expect(asked().querySelector('[role="alert"]')?.textContent).toContain('already belongs to another party');
      expect(asked().querySelectorAll('.mini').length).toBe(1);
      expect(yes().disabled).toBe(false);
    });

    it('keeps its frame and says nothing is waiting when names are decided or absent', () => {
      show([
        account({ id: 1, holder_name: 'Test User One', holder_name_status: 'confirmed' }),
        account({ id: 2, holder_name: 'Test User One', holder_name_status: 'rejected' }),
        account({ id: 3 }),
      ]);
      expect(asked().querySelectorAll('.mini').length).toBe(0);
      expect(flat(asked().querySelector('.meta'))).toBe('None to answer');
      expect(flat(asked())).toContain('No suggestions');
      expect(flat(asked())).not.toContain('A name shows up here');
      expect(asked().querySelector('button[aria-label="About Is this your name?"]')).not.toBeNull();
    });
  });

  describe('own payees', () => {
    it('asks about the payees after the question about the name', () => {
      show([suggested()], [ownPayee()]);
      const titles = [...root().querySelectorAll('h2')].map((h) => flat(h));
      expect(titles.indexOf('Is this your name?')).toBeLessThan(titles.indexOf('Is this payee you?'));
      expect(titles).toContain('Your payees');
    });

    it('asks nothing when no account is shown', () => {
      show([]);
      expect(text()).not.toContain('Is this payee you?');
    });
  });
});
