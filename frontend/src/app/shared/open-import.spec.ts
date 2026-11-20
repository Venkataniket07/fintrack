import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { ImportsService } from '../imports.service';
import { Snackbar } from './snackbar';
import { account } from '../testing/account-fixture';
import { commitResult, preview } from '../testing/import-fixture';
import { page } from '../testing/transaction-fixture';
import { ImportLauncher } from './open-import';

describe('ImportLauncher (the Import a statement popup, and what it says afterwards)', () => {
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: 'transactions', children: [] }]),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    TestBed.inject(Dialog).closeAll();
    http.verify();
  });

  const body = () => document.body.textContent?.replace(/\s+/g, ' ') ?? '';
  const settle = () => new Promise((r) => setTimeout(r, 0));

  async function open(from: number | null = null) {
    await TestBed.inject(ImportLauncher).open(undefined, from);
    TestBed.tick();
    http.expectOne('/api/accounts').flush([account({ id: 1, name: 'Test Savings' })]);
    await settle();
  }

  // Up to the commit being sent; its answer is the caller's to give.
  function startOne() {
    const input = document.querySelector<HTMLInputElement>('app-import-dialog input[type="file"]')!;
    Object.defineProperty(input, 'files', {
      value: [new File(['x'], 'one.xlsx')],
      configurable: true,
    });
    input.dispatchEvent(new Event('change'));
    TestBed.tick();
    document.querySelector('app-import-dialog form')!.dispatchEvent(new Event('submit'));
    TestBed.tick();
    http.expectOne('/api/imports/preview').flush(preview({ token: 'tok' }));
    TestBed.tick();
    return http.expectOne('/api/imports/commit');
  }

  async function importOne() {
    startOne().flush(commitResult());
    http.expectOne('/api/accounts').flush([account({ id: 1, name: 'Test Savings' })]);
    await settle();
  }

  it('opens the popup with its title', async () => {
    await open();
    expect(document.querySelector('app-import-dialog h2')?.textContent).toBe('Import a statement');
  });

  it('says what was added and what needs a look, and opens Transactions on those rows', async () => {
    await open();
    await importOne();
    const ask = http.expectOne(
      (r) => r.url === '/api/transactions' && r.params.get('kind') === 'review',
    );
    expect(ask.request.params.get('date_from')).toBe('2026-03-01');
    expect(ask.request.params.get('date_to')).toBe('2026-03-31');
    ask.flush(page([], { total: 2 }));
    await settle();
    expect(body()).toContain('Statement imported');
    expect(body()).toContain('10 new rows were added to Test Savings.');
    expect(body()).toContain('2 rows need a look under Review.');
    const go = vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
    [...document.querySelectorAll('button')]
      .find((b) => b.textContent?.trim() === 'Open Transactions')!
      .click();
    expect(go).toHaveBeenCalledWith('/transactions?from=2026-03-01&to=2026-03-31&kind=review');
  });

  it('tells the page behind that statements went in, so it reads again', async () => {
    const imports = TestBed.inject(ImportsService);
    await open();
    expect(imports.version()).toBe(0);
    await importOne();
    http.expectOne((r) => r.params.get('kind') === 'review').flush(page([], { total: 0 }));
    expect(imports.version()).toBe(1);
  });

  it('still says what was added when the count of rows to look at cannot be read', async () => {
    await open();
    await importOne();
    http
      .expectOne((r) => r.params.get('kind') === 'review')
      .flush('down', { status: 500, statusText: 'Server Error' });
    await settle();
    expect(body()).toContain('10 new rows were added to Test Savings.');
    expect(body()).not.toContain('need a look');
  });

  it('still says what was added when the popup is closed while the file is being saved', async () => {
    const imports = TestBed.inject(ImportsService);
    await open();
    const commit = startOne();
    TestBed.inject(Dialog).closeAll();
    await settle();
    expect(body()).not.toContain('Statement imported');
    commit.flush(commitResult());
    http.expectOne('/api/accounts').flush([account({ id: 1, name: 'Test Savings' })]);
    http.expectOne((r) => r.params.get('kind') === 'review').flush(page([], { total: 0 }));
    await settle();
    expect(imports.version()).toBe(1);
    expect(body()).toContain('10 new rows were added to Test Savings.');
  });

  it('says so when a file that was being saved is refused after the popup was closed', async () => {
    await open();
    const commit = startOne();
    TestBed.inject(Dialog).closeAll();
    await settle();
    commit.flush(
      { detail: { code: 'failed', message: 'The balance check failed.' } },
      { status: 422, statusText: 'Unprocessable' },
    );
    TestBed.tick();
    expect(TestBed.inject(Snackbar).current()?.text).toContain('The balance check failed.');
  });

  describe('while the steps after the import run in the background', () => {
    beforeEach(() => vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] }));
    afterEach(() => vi.useRealTimers());

    async function importRunning() {
      startOne().flush(commitResult({ steps: 'running', import_id: 7 }));
      http.expectOne('/api/accounts').flush([account({ id: 1, name: 'Test Savings' })]);
      http.expectOne((r) => r.params.get('kind') === 'review').flush(page([], { total: 0 }));
      await settle();
    }

    it('says the suggestions are still being worked out, and reads the pages again when they are ready', async () => {
      const imports = TestBed.inject(ImportsService);
      await open();
      await importRunning();
      expect(body()).toContain('still being worked out');
      expect(imports.version()).toBe(1);
      vi.advanceTimersByTime(1000);
      http.expectOne('/api/imports/7/steps').flush({ status: 'done' });
      expect(imports.version()).toBe(2);
      expect(TestBed.inject(Snackbar).current()).toBeNull();
    });

    it('tells the user when a step did not finish', async () => {
      await open();
      await importRunning();
      vi.advanceTimersByTime(1000);
      http.expectOne('/api/imports/7/steps').flush({ status: 'failed' });
      expect(TestBed.inject(Snackbar).current()?.text).toContain('did not finish');
    });

    it('asks nothing when the steps had already finished', async () => {
      await open();
      await importOne();
      http.expectOne((r) => r.params.get('kind') === 'review').flush(page([], { total: 0 }));
      vi.advanceTimersByTime(10_000);
      http.expectNone((r) => r.url.endsWith('/steps'));
    });
  });

  it('says nothing and changes nothing when the popup is closed without an import', async () => {
    const imports = TestBed.inject(ImportsService);
    await open();
    TestBed.inject(Dialog).closeAll();
    await settle();
    expect(imports.version()).toBe(0);
    expect(body()).not.toContain('imported');
  });
});
