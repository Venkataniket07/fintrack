import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, TestRequest, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { Router, provideRouter } from '@angular/router';
import { account } from '../../testing/account-fixture';
import { commitResult, preview } from '../../testing/import-fixture';
import { Imports } from './imports';

describe('Imports page', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<Imports>;
  let router: Router;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [Imports],
      providers: [provideRouter([{ path: 'imports', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
    router = TestBed.inject(Router);
    fixture = TestBed.createComponent(Imports);
    fixture.detectChanges();
    http.expectOne('/api/accounts').flush([account({ id: 1, name: 'Test Savings' })]);
    fixture.detectChanges();
  });

  afterEach(() => http.verify());

  const root = () => fixture.nativeElement as HTMLElement;
  const text = () => root().textContent?.replace(/\s+/g, ' ') ?? '';
  const button = (label: string) =>
    [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === label);
  const cards = () => root().querySelectorAll('app-import-card');

  function choose(...names: string[]) {
    const input = root().querySelector<HTMLInputElement>('input[type="file"]')!;
    Object.defineProperty(input, 'files', {
      value: names.map((n) => new File(['x'], n)),
      configurable: true,
    });
    input.dispatchEvent(new Event('change'));
    fixture.detectChanges();
  }

  const previewReq = () => http.expectOne('/api/imports/preview');
  const sent = (r: TestRequest) => ((r.request.body as FormData).get('file') as File).name;
  function flush(r: TestRequest, body: object, status = 200) {
    r.flush(body, { status, statusText: String(status) });
    fixture.detectChanges();
  }

  describe('before a file is chosen', () => {
    it('says what to do and offers the picker for the four file types', () => {
      expect(text()).toContain('No statements chosen');
      const input = root().querySelector<HTMLInputElement>('input[type="file"]')!;
      expect(input.multiple).toBe(true);
      expect(input.accept).toBe('.pdf,.xlsx,.xls,.csv');
      expect(root().querySelector(`label[for="${input.id}"]`)?.textContent).toContain('Choose statements');
      expect(cards().length).toBe(0);
    });

    it('sends nothing until files are chosen', () => {
      http.expectNone('/api/imports/preview');
    });
  });

  describe('opened from an account', () => {
    it('says which account the statements will go into when they could go into several', async () => {
      await router.navigateByUrl('/imports?account=1');
      fixture.detectChanges();
      expect(text()).toContain('Opened from Test Savings.');
      expect(text()).toContain('When a statement could belong to more than one account, Test Savings is chosen for you.');
    });

    it('hands the account to each statement card', async () => {
      await router.navigateByUrl('/imports?account=1');
      choose('one.xlsx');
      flush(previewReq(), preview());
      const card = fixture.debugElement.query(By.css('app-import-card'));
      expect(card.componentInstance.preferred()).toBe(1);
    });

    it('says nothing when there is no account in the address, or it is not a number', async () => {
      expect(text()).not.toContain('Opened from');
      await router.navigateByUrl('/imports?account=abc');
      fixture.detectChanges();
      expect(text()).not.toContain('Opened from');
    });

    it('says nothing about an account that is not in the list', async () => {
      await router.navigateByUrl('/imports?account=99');
      fixture.detectChanges();
      expect(text()).not.toContain('Opened from');
    });
  });

  it('links to the import history', () => {
    expect(root().querySelector('a[href="/imports/history"]')?.textContent).toContain('Import history');
  });

  describe('choosing files', () => {
    it('reads them one at a time, the next after the first is done', () => {
      choose('one.xlsx', 'two.xlsx', 'three.xlsx');
      expect(cards().length).toBe(3);
      const first = previewReq();
      expect(sent(first)).toBe('one.xlsx');
      expect(text()).toContain('Reading');
      expect(text()).toContain('Waiting');
      flush(first, preview({ token: 'a' }));
      const second = previewReq();
      expect(sent(second)).toBe('two.xlsx');
      flush(second, preview({ token: 'b' }));
      const third = previewReq();
      expect(sent(third)).toBe('three.xlsx');
      flush(third, preview({ token: 'c' }));
      expect(root().querySelectorAll('button').length).toBeGreaterThan(0);
      expect(text()).toContain('Balance check passed');
    });

    it('takes at most 20 and says how many were left out', () => {
      choose(...Array.from({ length: 23 }, (_, i) => `f${i}.xlsx`));
      expect(cards().length).toBe(20);
      expect(text()).toContain('Only 20 files at a time');
      expect(text()).toContain('3 were left out');
      flush(previewReq(), preview());
      http.match('/api/imports/preview');
    });

    it('keeps reading the other files when one fails, and says why that one failed', () => {
      choose('bad.xlsx', 'good.xlsx');
      flush(
        previewReq(),
        { detail: { code: 'unreadable', message: 'This file could not be read as a bank statement.' } },
        422,
      );
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('could not be read');
      flush(previewReq(), preview({ token: 'g' }));
      expect(cards().length).toBe(2);
      expect(text()).toContain('Balance check passed');
    });

    it('says the session ended when a file could not be read for want of one', () => {
      choose('one.xlsx');
      flush(previewReq(), { detail: 'Log in first.' }, 401);
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('session ended before this file was read');
    });

    it('says the API is not reachable instead of failing quietly', () => {
      choose('one.xlsx');
      previewReq().error(new ProgressEvent('error'));
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('local API');
    });

    it('removes a card', () => {
      choose('one.xlsx');
      flush(previewReq(), preview());
      button('Remove')!.click();
      fixture.detectChanges();
      expect(cards().length).toBe(0);
      expect(text()).toContain('No statements chosen');
    });
  });

  describe('an encrypted PDF', () => {
    const needPassword = (r: TestRequest) =>
      flush(r, { detail: { code: 'password_required', message: 'needs one' } }, 422);

    function type(value: string) {
      const input = root().querySelector<HTMLInputElement>('input[type="password"]')!;
      input.value = value;
      button('Open file')!.click();
      fixture.detectChanges();
    }

    it('asks for the password and does not hold up the next file', () => {
      choose('locked.pdf', 'plain.xlsx');
      needPassword(previewReq());
      expect(text()).toContain('not stored');
      const next = previewReq();
      expect(sent(next)).toBe('plain.xlsx');
      flush(next, preview());
    });

    it('sends the password with that file only, and shows the preview', () => {
      choose('locked.pdf');
      needPassword(previewReq());
      type('secret');
      const req = previewReq();
      expect(sent(req)).toBe('locked.pdf');
      expect((req.request.body as FormData).get('password')).toBe('secret');
      flush(req, preview({ token: 'p', file_type: 'pdf' }));
      expect(root().querySelector('input[type="password"]')).toBeNull();
      expect(text()).toContain('Balance check passed');
    });

    it('says when the password did not work and asks again', () => {
      choose('locked.pdf');
      needPassword(previewReq());
      type('wrong');
      needPassword(previewReq());
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('That password did not work.');
      expect(root().querySelector('input[type="password"]')).not.toBeNull();
    });

    it('does not keep the password in the page', () => {
      choose('locked.pdf');
      needPassword(previewReq());
      type('secret');
      flush(previewReq(), preview());
      expect(root().innerHTML).not.toContain('secret');
    });
  });

  describe('changing the bank', () => {
    it('asks for the preview again with that bank and shows the new match', () => {
      choose('one.xlsx');
      flush(previewReq(), preview({ token: 'tok', bank: 'HDFC' }));
      const select = root().querySelector<HTMLSelectElement>('select')!;
      select.value = 'SBI';
      select.dispatchEvent(new Event('change'));
      const req = http.expectOne((r) => r.url === '/api/imports/preview/tok');
      expect(req.request.params.get('bank')).toBe('SBI');
      flush(req, preview({ token: 'tok', bank: 'SBI', bank_source: 'user', bank_confidence: null }));
      expect(text()).toContain('Bank chosen by you');
    });

    it('says the preview expired when the server forgot it', () => {
      choose('one.xlsx');
      flush(previewReq(), preview({ token: 'tok' }));
      const select = root().querySelector<HTMLSelectElement>('select')!;
      select.value = 'SBI';
      select.dispatchEvent(new Event('change'));
      flush(
        http.expectOne((r) => r.url === '/api/imports/preview/tok'),
        { detail: { code: 'preview_expired', message: 'This preview has expired. Choose the file again.' } },
        410,
      );
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('has expired');
    });
  });

  describe('importing', () => {
    beforeEach(() => {
      choose('one.xlsx');
      flush(previewReq(), preview({ token: 'tok' }));
    });

    it('saves nothing until Import is pressed', () => {
      http.expectNone('/api/imports/commit');
    });

    it('commits the decision with the token, bank and the count the user saw', () => {
      button('Import')!.click();
      fixture.detectChanges();
      expect(button('Import')!.disabled).toBe(true);
      const req = http.expectOne('/api/imports/commit');
      expect(req.request.body).toEqual({
        token: 'tok',
        bank: 'HDFC',
        account_id: 1,
        accept_breaks: false,
        skip_deposit: false,
        expected_rows_new: 10,
      });
      flush(req, commitResult({ rows_new: 10, rows_duplicate: 2 }), 200);
      http.expectOne('/api/accounts').flush([account({ id: 1, name: 'Test Savings' })]);
      fixture.detectChanges();
      expect(text()).toContain('Imported 10 new rows into Test Savings');
      expect(root().querySelector('[aria-live="polite"]')?.textContent).toContain('Imported 10 new rows from one.xlsx');
    });

    it('shows why a refusal happened and leaves the file ready to try again', () => {
      button('Import')!.click();
      flush(
        http.expectOne('/api/imports/commit'),
        { detail: { code: 'bank_mismatch', message: 'That account is at SBI, this statement is from HDFC.' } },
        409,
      );
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('That account is at SBI');
      expect(button('Import')!.disabled).toBe(false);
    });

    describe('when the session ended under Import', () => {
      const refuse = () => flush(http.expectOne('/api/imports/commit'), { detail: 'Log in first.' }, 401);

      it('says Not saved with a Retry, keeps the file ready and sends nothing by itself', () => {
        button('Import')!.click();
        refuse();
        expect(root().querySelector('[role="alert"]')?.textContent).toContain('Not saved');
        expect(button('Retry')).toBeDefined();
        expect(button('Import')!.disabled).toBe(false);
        http.expectNone('/api/imports/commit');
      });

      it('sends the same decision once more on Retry, and only once', () => {
        button('Import')!.click();
        const first = http.expectOne('/api/imports/commit');
        const body = first.request.body;
        flush(first, { detail: 'Log in first.' }, 401);
        button('Retry')!.click();
        fixture.detectChanges();
        expect(button('Retry')).toBeUndefined();
        const again = http.expectOne('/api/imports/commit');
        expect(again.request.body).toEqual(body);
        flush(again, commitResult({ rows_new: 10, rows_duplicate: 2 }));
        http.expectOne('/api/accounts').flush([account({ id: 1, name: 'Test Savings' })]);
        fixture.detectChanges();
        expect(text()).toContain('Imported 10 new rows into Test Savings');
      });

      it('offers no Retry when the refusal has a reason of its own', () => {
        button('Import')!.click();
        flush(
          http.expectOne('/api/imports/commit'),
          { detail: { code: 'bank_mismatch', message: 'That account is at SBI, this statement is from HDFC.' } },
          409,
        );
        expect(button('Retry')).toBeUndefined();
      });
    });

    it('turns an expired preview into a file to choose again', () => {
      button('Import')!.click();
      flush(
        http.expectOne('/api/imports/commit'),
        { detail: { code: 'preview_expired', message: 'This preview has expired. Choose the file again.' } },
        410,
      );
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('has expired');
      expect(button('Import')).toBeUndefined();
    });

    it('dismisses a finished file', () => {
      button('Import')!.click();
      flush(http.expectOne('/api/imports/commit'), commitResult());
      http.expectOne('/api/accounts').flush([account()]);
      fixture.detectChanges();
      button('Dismiss')!.click();
      fixture.detectChanges();
      expect(cards().length).toBe(0);
    });
  });

  it('sends Import anyway with accept_breaks only for a failed check', () => {
    choose('one.xlsx');
    flush(
      previewReq(),
      preview({
        token: 'tok',
        balance: {
          status: 'fail',
          breaks: [{ row: 2, txn_date: '2026-03-05', debit_paise: 100, credit_paise: 0, balance_paise: 5 }],
          footer: [],
          unreadable: [],
          problem_count: 1,
        },
      }),
    );
    http.expectNone('/api/imports/commit');
    button('Import anyway')!.click();
    const req = http.expectOne('/api/imports/commit');
    expect((req.request.body as { accept_breaks: boolean }).accept_breaks).toBe(true);
    flush(req, commitResult({ breaks_accepted: true, balance_check: 'fail' }));
    http.expectOne('/api/accounts').flush([account()]);
  });
});
