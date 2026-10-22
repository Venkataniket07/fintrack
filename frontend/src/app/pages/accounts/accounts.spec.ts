import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { Account } from '../../models/account';
import { account } from '../../testing/account-fixture';
import { Accounts } from './accounts';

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

  afterEach(() => http.verify());

  const root = () => fixture.nativeElement as HTMLElement;
  const text = () => root().textContent?.replace(/\s+/g, ' ') ?? '';
  const button = (label: string) =>
    [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === label);

  function show(accounts: Account[]) {
    http.expectOne('/api/accounts').flush(accounts);
    fixture.detectChanges();
  }

  const suggested = () =>
    account({ id: 1, holder_name: 'Test User One', holder_name_status: 'suggested' });

  describe('states', () => {
    it('says it is loading while the request is out', () => {
      expect(root().querySelector('[role="status"]')?.textContent).toContain('Loading accounts');
      http.expectOne('/api/accounts').flush([]);
    });

    it('says what to do when there are no accounts', () => {
      show([]);
      expect(text()).toContain('No accounts yet');
      const link = root().querySelector('a');
      expect(link?.getAttribute('href')).toBe('/imports');
      expect(root().querySelector('table')).toBeNull();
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
  });

  describe('list', () => {
    it('shows name, bank, number, kind and a labelled table', () => {
      show([
        account({ id: 1, name: 'Test Savings', bank: 'HDFC', account_no_masked: 'XXXX0001' }),
        account({ id: 2, kind: 'credit_card', name: 'Test Card', bank: null, account_no_masked: null }),
      ]);
      const headers = [...root().querySelectorAll('thead th')].map((h) => h.textContent?.trim());
      expect(headers).toEqual(['Account', 'Type', 'Balance']);
      const rows = root().querySelectorAll('tbody tr');
      expect(rows.length).toBe(2);
      expect(rows[0].textContent).toContain('Test Savings');
      expect(rows[0].textContent).toContain('HDFC');
      expect(rows[0].textContent).toContain('XXXX0001');
      expect(rows[0].textContent).toContain('Savings');
      expect(rows[1].textContent).toContain('Credit card');
    });

    it('shows a snapshot balance with its date and where it came from', () => {
      show([
        account({
          snapshot: { snapshot_date: '2026-03-31', balance_paise: 33_535_000, source: 'statement_header' },
        }),
      ]);
      expect(text()).toContain('₹3,35,350.00');
      expect(text()).toContain('as of 31 Mar 2026, from statement header');
    });

    it('labels each source of a balance', () => {
      show([
        account({ id: 1, snapshot: { snapshot_date: '2026-03-31', balance_paise: 100, source: 'statement_footer' } }),
        account({ id: 2, snapshot: { snapshot_date: '2026-04-30', balance_paise: 100, source: 'manual' } }),
      ]);
      expect(text()).toContain('as of 31 Mar 2026, from statement footer');
      expect(text()).toContain('as of 30 Apr 2026, entered by you');
    });

    it('does not invent a balance when none was recorded', () => {
      show([account()]);
      expect(text()).toContain('No balance recorded');
      expect(text()).not.toContain('₹');
    });

    it('writes a negative balance as an amount followed by Dr', () => {
      show([
        account({
          kind: 'credit_card',
          snapshot: { snapshot_date: '2026-03-31', balance_paise: -15_000, source: 'manual' },
        }),
      ]);
      expect(text()).toContain('₹150.00 Dr');
      expect(text()).not.toContain('−');
    });

    it('shows a zero balance as a balance', () => {
      show([account({ snapshot: { snapshot_date: '2026-03-31', balance_paise: 0, source: 'manual' } })]);
      expect(text()).toContain('₹0.00');
      expect(text()).not.toContain('No balance recorded');
    });

    it('names the savings account a deposit is swept from', () => {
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
      const rows = root().querySelectorAll('tbody tr');
      expect(rows[1].textContent).toContain('Deposit');
      expect(rows[1].textContent).toContain('Sweeps from Test SBI Savings');
      expect(rows[1].textContent).toContain('as of 21 Oct 2026, from statement header');
    });
  });

  describe('own-name suggestion', () => {
    it('asks, with the reason, and sends nothing by itself', () => {
      show([suggested()]);
      expect(text()).toContain('Is this your name?');
      expect(text()).toContain('Test User One');
      expect(text()).toContain('Nothing is linked without your say-so');
      http.expectNone('/api/accounts/1/own-name/confirm');
      http.expectNone('/api/accounts/1/own-name/reject');
    });

    it('has separate confirm and reject buttons tied to the question', () => {
      show([suggested()]);
      for (const label of ['Yes, that’s me', 'No, not me']) {
        const b = button(label)!;
        const target = root().querySelector(`#${b.getAttribute('aria-describedby')}`);
        expect(target?.textContent).toContain('Test User One');
      }
    });

    it('confirms on click, then drops the question and announces it', () => {
      show([suggested()]);
      button('Yes, that’s me')!.click();
      fixture.detectChanges();
      expect(button('Yes, that’s me')!.disabled).toBe(true); // no double click while saving
      http
        .expectOne('/api/accounts/1/own-name/confirm')
        .flush({ ...suggested(), holder_name_status: 'confirmed' });
      fixture.detectChanges();
      expect(text()).not.toContain('Is this your name?');
      const live = root().querySelector('[aria-live="polite"]');
      expect(live?.textContent).toContain('Saved “Test User One” as your own name.');
    });

    it('rejects on click and says nothing was saved', () => {
      show([suggested()]);
      button('No, not me')!.click();
      http
        .expectOne('/api/accounts/1/own-name/reject')
        .flush({ ...suggested(), holder_name_status: 'rejected' });
      fixture.detectChanges();
      expect(text()).not.toContain('Is this your name?');
      expect(root().querySelector('[aria-live="polite"]')?.textContent).toContain('Not saved.');
    });

    it('keeps the question and shows why when the name cannot be saved', () => {
      show([suggested()]);
      button('Yes, that’s me')!.click();
      http
        .expectOne('/api/accounts/1/own-name/confirm')
        .flush({ detail: 'name alias already belongs to another party' }, { status: 409, statusText: 'Conflict' });
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('already belongs to another party');
      expect(text()).toContain('Is this your name?');
      expect(button('Yes, that’s me')!.disabled).toBe(false);
    });

    it('asks nothing about names that are decided or absent', () => {
      show([
        account({ id: 1, holder_name: 'Test User One', holder_name_status: 'confirmed' }),
        account({ id: 2, holder_name: 'Test User One', holder_name_status: 'rejected' }),
        account({ id: 3 }),
      ]);
      expect(text()).not.toContain('Is this your name?');
      expect(button('Yes, that’s me')).toBeUndefined();
    });
  });
});
