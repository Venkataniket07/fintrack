import { DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, TestRequest, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { provideRouter } from '@angular/router';
import { Preview } from '../../models/import';
import { account } from '../../testing/account-fixture';
import { commitResult, preview } from '../../testing/import-fixture';
import { ImportData, ImportDialog } from './import-dialog';

// A statement the file matches to no single account, so the user has to say where it goes.
const choosing = (over: Partial<Preview> = {}) =>
  preview({
    account: {
      status: 'choose',
      account_id: null,
      candidates: [
        { account_id: 1, name: 'Test Savings', account_no_masked: null, rows_duplicate: 2 },
        { account_id: 2, name: 'Test Current', account_no_masked: null, rows_duplicate: 0 },
      ],
      proposal: null,
    },
    ...over,
  });

describe('Import a statement popup', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<ImportDialog>;
  let data: ImportData;
  let close: ReturnType<typeof vi.fn>;
  let ref: { close: unknown; config: { closePredicate?: (result?: unknown) => boolean }; overlayRef: unknown };
  // What Escape, Close and the backdrop ask before the popup goes.
  const mayClose = () => ref.config.closePredicate!(undefined);

  async function open(from: number | null = null) {
    data = { account: from, done: [], saving: 0 };
    close = vi.fn();
    await TestBed.configureTestingModule({
      imports: [ImportDialog],
      providers: [
        { provide: DIALOG_DATA, useValue: data },
        { provide: DialogRef, useValue: (ref = { close, config: {}, overlayRef: { hasAttached: () => true, overlayElement: document.body } }) },
        provideRouter([{ path: 'imports/history', children: [] }]),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(ImportDialog);
    fixture.detectChanges();
    http
      .expectOne('/api/accounts')
      .flush([
        account({ id: 1, name: 'Test Savings' }),
        account({ id: 2, name: 'Test Current', account_no_masked: 'XXXX0002' }),
      ]);
    fixture.detectChanges();
  }

  afterEach(() => http.verify());

  const root = () => fixture.nativeElement as HTMLElement;
  const text = () => root().textContent?.replace(/\s+/g, ' ') ?? '';
  const button = (label: string) => [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === label);
  const cards = () => root().querySelectorAll('app-import-card');
  const previewReq = () => http.expectOne('/api/imports/preview');
  const sent = (r: TestRequest) => ((r.request.body as FormData).get('file') as File).name;
  const flush = (r: TestRequest, body: object, status = 200) => {
    r.flush(body, { status, statusText: String(status) });
    fixture.detectChanges();
  };

  function files(...names: string[]) {
    const input = root().querySelector<HTMLInputElement>('input[type="file"]')!;
    Object.defineProperty(input, 'files', { value: names.map((n) => new File(['x'], n)), configurable: true });
    input.dispatchEvent(new Event('change'));
    fixture.detectChanges();
  }

  function importAndCheck() {
    root().querySelector('form')!.dispatchEvent(new Event('submit'));
    fixture.detectChanges();
  }

  const choose = (...names: string[]) => {
    files(...names);
    importAndCheck();
  };

  // The rest of a successful import of the first file: the answer to the import, and the accounts read again.
  function committed(result = commitResult(), request?: TestRequest) {
    flush(request ?? http.expectOne('/api/imports/commit'), result);
    http
      .expectOne('/api/accounts')
      .flush([account({ id: 1, name: 'Test Savings' }), account({ id: 2, name: 'Test Current' })]);
    fixture.detectChanges();
  }

  const current = () => root().querySelector('[aria-current="step"]')?.textContent?.trim();

  describe('steps', () => {
    beforeEach(() => open());

    it('names the three steps and marks where the popup is', () => {
      expect([...root().querySelectorAll('app-stepper li')].map((l) => l.textContent?.trim())).toEqual([
        'Choose',
        'Check',
        'Confirm',
      ]);
      expect(current()).toBe('Choose');
      expect(button('Back')).toBeUndefined();
      choose('one.xlsx');
      previewReq();
      expect(current()).toBe('Check');
    });

    it('goes back to choosing, stopping the read, with nothing to ask about', () => {
      choose('one.xlsx');
      const read = previewReq();
      button('Back')!.click();
      fixture.detectChanges();
      expect(read.cancelled).toBe(true);
      expect(current()).toBe('Choose');
      expect(cards().length).toBe(0);
      expect(button('Import and check')!.disabled).toBe(true);
    });

    it('asks before Back loses a file that waits for an answer, and keeps it on Stay', () => {
      choose('one.xlsx');
      flush(previewReq(), choosing());
      button('Back')!.click();
      fixture.detectChanges();
      expect(text()).toContain('lose the files still waiting');
      expect(cards().length).toBe(1);
      button('Keep checking')!.click();
      fixture.detectChanges();
      expect(cards().length).toBe(1);
      button('Back')!.click();
      fixture.detectChanges();
      button('Yes, go back')!.click();
      fixture.detectChanges();
      expect(cards().length).toBe(0);
      expect(current()).toBe('Choose');
    });

    it('asks before closing only while a file waits for an answer', () => {
      expect(mayClose()).toBe(true);
      choose('one.xlsx');
      const read = previewReq();
      expect(mayClose()).toBe(true);
      flush(read, choosing());
      expect(mayClose()).toBe(false);
      fixture.detectChanges();
      expect(text()).toContain('Close and lose the files still waiting?');
    });
  });

  describe('dropping files', () => {
    beforeEach(() => open());

    const drop = (...names: string[]) => {
      const event = new Event('drop', { cancelable: true });
      Object.defineProperty(event, 'dataTransfer', { value: { files: names.map((n) => new File(['x'], n)) } });
      root().querySelector('form')!.dispatchEvent(event);
      fixture.detectChanges();
      return event;
    };

    it('takes dropped files, names them, and reads nothing before Import and check', () => {
      expect(drop('one.csv', 'two.pdf').defaultPrevented).toBe(true);
      expect(text()).toContain('one.csv, two.pdf');
      expect(button('Import and check')!.disabled).toBe(false);
      http.expectNone('/api/imports/preview');
    });

    it('takes no more than twenty, and says so', () => {
      drop(...Array.from({ length: 21 }, (_, i) => `f${i}.csv`));
      expect(text()).toContain('1 were left out');
    });
  });

  describe('before a file is chosen', () => {
    beforeEach(() => open());

    it('asks for the account and the file, as the mockup does, with the four file types', () => {
      expect(root().querySelector('h2')?.textContent).toBe('Import a statement');
      const options = [...root().querySelectorAll('#import-account option')].map((o) => o.textContent?.trim());
      expect(options).toEqual(['Choose from the file', 'Test Savings · XXXX0001', 'Test Current · XXXX0002']);
      const input = root().querySelector<HTMLInputElement>('input[type="file"]')!;
      expect(input.multiple).toBe(true);
      expect(input.accept).toBe('.pdf,.xlsx,.xls,.csv');
      expect(text()).toContain('PDF, Excel or CSV from your bank.');
      expect(cards().length).toBe(0);
    });

    it('does not mark the file field invalid before anything is chosen', () => {
      const input = root().querySelector<HTMLInputElement>('input[type="file"]')!;
      expect(input.required).toBe(false);
      expect(input.matches(':invalid')).toBe(false);
    });

    it('puts focus on the first file when Import and check replaces the form, so Tab does not start over', () => {
      choose('one.xlsx');
      previewReq();
      fixture.detectChanges();
      const heading = root().querySelector('.cards h3');
      expect(heading).not.toBeNull();
      expect(document.activeElement).toBe(heading);
    });

    it('does not import until files are chosen, and sends nothing before Import and check', () => {
      expect(button('Import and check')!.disabled).toBe(true);
      files('one.xlsx');
      expect(button('Import and check')!.disabled).toBe(false);
      http.expectNone('/api/imports/preview');
    });

    it('closes with Cancel and links to the import history', () => {
      button('Cancel')!.click();
      expect(close).toHaveBeenCalled();
      const link = root().querySelector<HTMLAnchorElement>('a[href="/imports/history"]')!;
      expect(link.textContent).toContain('Import history');
      link.click();
      expect(close).toHaveBeenCalledTimes(2);
    });

    it('takes at most 20 files and says how many were left out', () => {
      files(...Array.from({ length: 23 }, (_, i) => `f${i}.xlsx`));
      expect(text()).toContain('Only 20 files at a time');
      expect(text()).toContain('3 were left out');
      importAndCheck();
      expect(cards().length + root().querySelectorAll('.line').length).toBe(20);
      flush(previewReq(), preview({ rows_new: 0, rows_duplicate: 12 }));
      http.match('/api/imports/preview');
    });
  });

  describe('opened from an account', () => {
    it('chooses that account in the list', async () => {
      await open(2);
      expect(root().querySelector<HTMLSelectElement>('#import-account')!.value).toBe('2');
    });

    it('hands the account to a statement that could go into several, and imports it there at once', async () => {
      await open(2);
      choose('one.xlsx');
      flush(previewReq(), choosing({ token: 'tok' }));
      const req = http.expectOne('/api/imports/commit');
      expect(req.request.body).toEqual({
        token: 'tok',
        bank: 'HDFC',
        account_id: 2,
        accept_breaks: false,
        skip_deposit: false,
        expected_rows_new: 12,
      });
      committed(commitResult({ account_id: 2, rows_new: 12, rows_duplicate: 0 }), req);
    });

    it('chooses the account from the list for a statement that could go into several', async () => {
      await open();
      const select = root().querySelector<HTMLSelectElement>('#import-account')!;
      select.value = '1';
      select.dispatchEvent(new Event('change'));
      choose('one.xlsx');
      flush(previewReq(), choosing({ token: 'tok' }));
      const req = http.expectOne('/api/imports/commit');
      expect(req.request.body.account_id).toBe(1);
      committed(commitResult(), req);
    });
  });

  describe('a statement with nothing to decide', () => {
    beforeEach(() => open());

    it('is imported at once with the count that would have been shown, and the popup closes with the answer', () => {
      choose('one.xlsx');
      expect(text()).toContain('Reading and checking');
      flush(previewReq(), preview({ token: 'tok' }));
      expect(text()).toContain('Importing one.xlsx');
      expect(root().querySelector('button.primary')).toBeNull();
      const req = http.expectOne('/api/imports/commit');
      expect(req.request.body).toEqual({
        token: 'tok',
        bank: 'HDFC',
        account_id: 1,
        accept_breaks: false,
        skip_deposit: false,
        expected_rows_new: 10,
      });
      committed(commitResult(), req);
      expect(data.done).toEqual([
        {
          file: 'one.xlsx',
          account: 'Test Savings',
          from: '2026-03-01',
          to: '2026-03-31',
          result: commitResult(),
        },
      ]);
      expect(close).toHaveBeenCalled();
    });

    it('reads the files one at a time and imports each as it is read', () => {
      choose('one.xlsx', 'two.xlsx');
      const first = previewReq();
      expect(sent(first)).toBe('one.xlsx');
      expect(text()).toContain('Waiting');
      flush(first, preview({ token: 'a' }));
      const second = previewReq();
      expect(sent(second)).toBe('two.xlsx');
      flush(second, preview({ token: 'b' }));
      expect(http.match('/api/imports/commit').length).toBe(2);
    });

    it('does not close until every file is in', () => {
      choose('one.xlsx', 'two.xlsx');
      flush(previewReq(), preview({ token: 'a' }));
      flush(previewReq(), preview({ token: 'b' }));
      const [one, two] = http.match('/api/imports/commit');
      flush(one, commitResult());
      http.expectOne('/api/accounts').flush([account()]);
      expect(close).not.toHaveBeenCalled();
      flush(two, commitResult());
      http.expectOne('/api/accounts').flush([account()]);
      expect(close).toHaveBeenCalledTimes(1);
      expect(data.done.length).toBe(2);
    });

    it('shows the file on its card when the import is refused, and does not close', () => {
      choose('one.xlsx');
      flush(previewReq(), preview({ token: 'tok' }));
      flush(
        http.expectOne('/api/imports/commit'),
        { detail: { code: 'bank_mismatch', message: 'That account is at SBI, this statement is from HDFC.' } },
        409,
      );
      expect(cards().length).toBe(1);
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('That account is at SBI');
      expect(button('Import')!.disabled).toBe(false);
      expect(close).not.toHaveBeenCalled();
    });
  });

  describe('a statement that needs the user', () => {
    beforeEach(async () => {
      await open();
      choose('one.xlsx');
    });

    it('waits on its card and saves nothing', () => {
      flush(previewReq(), choosing({ token: 'tok' }));
      expect(cards().length).toBe(1);
      expect(text()).toContain('Import into');
      http.expectNone('/api/imports/commit');
    });

    it('imports into the account the user picks, with the count they saw', () => {
      flush(previewReq(), choosing({ token: 'tok' }));
      root().querySelector<HTMLInputElement>('input[type="radio"]')!.click();
      fixture.detectChanges();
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
      committed(commitResult(), req);
      expect(close).toHaveBeenCalled();
    });

    it('sends Import anyway with accept_breaks only for a failed check', () => {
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
      committed(commitResult({ breaks_accepted: true, balance_check: 'fail' }), req);
    });

    it('turns an expired preview into a file to choose again', () => {
      flush(previewReq(), choosing({ token: 'tok' }));
      root().querySelector<HTMLInputElement>('input[type="radio"]')!.click();
      fixture.detectChanges();
      button('Import')!.click();
      flush(
        http.expectOne('/api/imports/commit'),
        { detail: { code: 'preview_expired', message: 'This preview has expired. Choose the file again.' } },
        410,
      );
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('has expired');
      expect(button('Import')).toBeUndefined();
    });

    it('says Not saved with a Retry when the session ended under Import, and sends it once more on Retry only', () => {
      flush(previewReq(), choosing({ token: 'tok' }));
      root().querySelector<HTMLInputElement>('input[type="radio"]')!.click();
      fixture.detectChanges();
      button('Import')!.click();
      const first = http.expectOne('/api/imports/commit');
      const body = first.request.body;
      flush(first, { detail: 'Log in first.' }, 401);
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('Not saved');
      http.expectNone('/api/imports/commit');
      button('Retry')!.click();
      fixture.detectChanges();
      const again = http.expectOne('/api/imports/commit');
      expect(again.request.body).toEqual(body);
      committed(commitResult(), again);
    });

    it('goes back to the start when the only file is removed', () => {
      flush(previewReq(), choosing({ token: 'tok' }));
      button('Remove')!.click();
      fixture.detectChanges();
      expect(cards().length).toBe(0);
      expect(root().querySelector('input[type="file"]')).not.toBeNull();
      expect(close).not.toHaveBeenCalled();
    });
  });

  describe('files that could not be read', () => {
    beforeEach(() => open());

    it('keeps reading the other files when one fails, and says why that one failed', () => {
      choose('bad.xlsx', 'good.xlsx');
      flush(
        previewReq(),
        { detail: { code: 'unreadable', message: 'This file could not be read as a bank statement.' } },
        422,
      );
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('could not be read');
      flush(previewReq(), preview({ token: 'g' }));
      committed();
      expect(close).not.toHaveBeenCalled(); // the failed file still waits for Remove
      button('Remove')!.click();
      fixture.detectChanges();
      expect(close).toHaveBeenCalled();
    });

    it('stops the read that is running when its file is removed, and goes on to the next file', () => {
      choose('slow.pdf', 'next.xlsx');
      const running = previewReq();
      expect(sent(running)).toBe('slow.pdf');
      button('Stop reading')!.click();
      fixture.detectChanges();
      expect(running.cancelled).toBe(true);
      expect(sent(previewReq())).toBe('next.xlsx');
    });

    it('stops the read that is running when the popup is closed', () => {
      choose('slow.pdf');
      const running = previewReq();
      fixture.destroy();
      expect(running.cancelled).toBe(true);
    });

    it('says a file took too long when the API never answered, and goes on to the next', () => {
      vi.useFakeTimers();
      try {
        choose('stuck.pdf', 'next.xlsx');
        previewReq();
        vi.advanceTimersByTime(151_000);
        fixture.detectChanges();
        expect(text()).toContain('did not answer in time');
        expect(sent(previewReq())).toBe('next.xlsx');
      } finally {
        vi.useRealTimers();
      }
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
  });

  describe('an encrypted PDF', () => {
    beforeEach(() => open());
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
      http.expectOne('/api/imports/commit');
    });

    it('sends the password with that file only, then imports it', () => {
      choose('locked.pdf');
      needPassword(previewReq());
      type('secret');
      const req = previewReq();
      expect(sent(req)).toBe('locked.pdf');
      expect((req.request.body as FormData).get('password')).toBe('secret');
      flush(req, preview({ token: 'p', file_type: 'pdf' }));
      expect(root().querySelector('input[type="password"]')).toBeNull();
      http.expectOne('/api/imports/commit');
    });

    it('says when the password did not work and asks again, and does not keep it', () => {
      choose('locked.pdf');
      needPassword(previewReq());
      type('wrong');
      needPassword(previewReq());
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('That password did not work.');
      expect(root().querySelector('input[type="password"]')).not.toBeNull();
      expect(root().innerHTML).not.toContain('wrong');
    });
  });

  describe('changing the bank', () => {
    beforeEach(async () => {
      await open();
      choose('one.xlsx');
      flush(previewReq(), choosing({ token: 'tok', bank: null }));
    });

    function pick(bank: string) {
      const select = root().querySelector<HTMLSelectElement>('app-import-card select')!;
      select.value = bank;
      select.dispatchEvent(new Event('change'));
    }

    it('asks for the preview again with that bank and shows the new match', () => {
      pick('SBI');
      const req = http.expectOne((r) => r.url === '/api/imports/preview/tok');
      expect(req.request.params.get('bank')).toBe('SBI');
      flush(req, choosing({ token: 'tok', bank: 'SBI', bank_source: 'user', bank_confidence: null }));
      expect(text()).toContain('Bank chosen by you');
    });

    it('says the preview expired when the server forgot it', () => {
      pick('SBI');
      flush(
        http.expectOne((r) => r.url === '/api/imports/preview/tok'),
        { detail: { code: 'preview_expired', message: 'This preview has expired. Choose the file again.' } },
        410,
      );
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('has expired');
    });
  });

  it('hands the chosen account to the card of a statement that needs the user', async () => {
    await open(1);
    choose('one.xlsx');
    flush(previewReq(), preview({ token: 'tok', layout_changed: 'HDFC' }));
    expect(fixture.debugElement.query(By.css('app-import-card')).componentInstance.preferred()).toBe(1);
  });
});
