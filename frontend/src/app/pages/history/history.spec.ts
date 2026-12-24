import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, TestRequest, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { AccountCoverage, HistoryItem } from '../../models/history';
import { buttonIn, flat, tick } from '../../testing/dialog-helpers';
import { UndoPreview } from '../../models/history';
import { coverage, item, undoPreview, undoResult } from '../../testing/history-fixture';
import { ImportHistory } from './history';
import { ImportLauncher } from '../../shared/open-import';

describe('Import history page', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<ImportHistory>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ImportHistory],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(ImportHistory);
    fixture.detectChanges();
  });

  afterEach(() => {
    TestBed.inject(Dialog).closeAll();
    http.verify();
  });

  const root = () => fixture.nativeElement as HTMLElement;
  const text = () => root().textContent?.replace(/\s+/g, ' ') ?? '';
  const button = (label: string) =>
    [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === label);
  const dialog = () => root().querySelector('[role="dialog"]');
  const rows = () => [...root().querySelectorAll('table.imports tbody tr')];
  // A row opens its details in a CDK dialog on the page body; the actions are there.
  const detail = () => document.querySelector('app-history-detail') as HTMLElement | null;
  const inDetail = (label: string) => (detail() ? buttonIn(detail()!, label) : undefined);

  function details(row = 0) {
    rows()[row].querySelector<HTMLButtonElement>('button.open')!.click();
    tick();
    fixture.detectChanges();
  }

  // Opens a row's details and chooses one of its actions; the page then asks, as before.
  function choose(label: string, row = 0) {
    details(row);
    inDetail(label)!.click();
    tick();
    fixture.detectChanges();
  }

  function show(items: HistoryItem[], cover: AccountCoverage[] = []) {
    http.expectOne('/api/imports').flush(items);
    http.expectOne('/api/imports/coverage').flush(cover);
    fixture.detectChanges();
  }

  function reload(items: HistoryItem[], cover: AccountCoverage[] = []) {
    show(items, cover);
  }

  function refuse(r: TestRequest, code: string, message: string, status: number) {
    r.flush({ detail: { code, message } }, { status, statusText: String(status) });
    fixture.detectChanges();
  }

  describe('states', () => {
    it('says it is loading while the requests are out', () => {
      expect(root().querySelector('[role="status"]')?.textContent).toContain('Loading');
      show([]);
    });

    it('says what to do when nothing was imported', () => {
      show([]);
      expect(text()).toContain('No imports yet');
      const opens = vi.spyOn(TestBed.inject(ImportLauncher), 'open').mockResolvedValue();
      [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === 'Import a statement')!.click();
      expect(opens).toHaveBeenCalled();
      expect(root().querySelector('table')).toBeNull();
    });

    it('shows a plain error with a working retry', () => {
      http.expectOne('/api/imports').flush('down', { status: 500, statusText: 'Server Error' });
      http.match('/api/imports/coverage');
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('Could not load the import history');
      button('Retry')!.click();
      show([item()]);
      expect(root().querySelector('[role="alert"]')).toBeNull();
      expect(text()).toContain('test-statement.xlsx');
    });
  });

  describe('the list', () => {
    it('has labelled columns and one row per import, in the order given', () => {
      show([item({ id: 2, file_name: 'second.xlsx' }), item({ id: 1, file_name: 'first.xlsx' })]);
      const heads = [...root().querySelectorAll('table.imports thead th')].map((h) => h.textContent?.trim());
      expect(heads).toEqual(['Statement', 'Period', 'Rows', 'Balance check', 'Imported']);
      expect(rows().length).toBe(2);
      expect(rows()[0].textContent).toContain('second.xlsx');
      expect(rows()[1].textContent).toContain('first.xlsx');
    });

    it('shows file, account, bank, period, counts, result and date', () => {
      show([item()]);
      const row = rows()[0].textContent?.replace(/\s+/g, ' ') ?? '';
      expect(row).toContain('test-statement.xlsx');
      expect(row).toContain('Test Savings');
      expect(row).toContain('HDFC');
      expect(row).toContain('01 Mar 2026 to 31 Mar 2026');
      expect(row).toContain('10 new');
      expect(row).toContain('2 duplicates');
      expect(row).toContain('Passed');
      expect(row).toContain('20 Oct 2026');
    });

    it('says so when an import has no period', () => {
      show([item({ period_from: null, period_to: null })]);
      expect(rows()[0].textContent).toContain('No period recorded');
    });

    it('marks an import kept with breaks, in words', () => {
      show([item({ balance_check: 'fail', balance_breaks: 3, breaks_accepted: true })]);
      expect(rows()[0].textContent).toContain('Failed');
      expect(rows()[0].textContent).toContain('Imported with breaks');
      expect(rows()[0].textContent).toContain('3');
    });

    it('says when the balance check could not run', () => {
      show([item({ balance_check: 'not_run' })]);
      expect(rows()[0].textContent).toContain('Not run');
    });

    it('marks an undone import and offers no second undo', () => {
      show([item({ status: 'undone', undone_at: '2026-10-21T09:00:00Z' })]);
      expect(rows()[0].textContent).toContain('Undone 21 Oct 2026');
      details();
      expect(flat(detail())).toContain('Undone 21 Oct 2026');
      expect(inDetail('Undo')).toBeUndefined();
    });

    it('offers undo for an active import', () => {
      show([item()]);
      details();
      expect(inDetail('Undo')).toBeDefined();
    });

    it('keeps the actions out of the list: a row shows what matters and opens the rest', () => {
      show([item()]);
      expect(button('Undo')).toBeUndefined();
      expect(button('Delete file')).toBeUndefined();
      expect(root().querySelector('a[download]')).toBeNull();
      expect(detail()).toBeNull();
    });
  });

  describe('the details', () => {
    it('opens from the file name, or from a click on the row, once', () => {
      show([item()]);
      details();
      expect(document.querySelectorAll('app-history-detail').length).toBe(1);
      inDetail('Close')!.click();
      tick();
      expect(detail()).toBeNull();
      rows()[0].querySelector<HTMLElement>('td')!.click();
      tick();
      expect(document.querySelectorAll('app-history-detail').length).toBe(1);
    });

    it('is a dialog labelled by the file name, with the facts of the import', () => {
      show([item({ balance_check: 'fail', balance_breaks: 3, breaks_accepted: true, file_size: 12_345 })]);
      details();
      expect(document.querySelector('[role="dialog"]')?.getAttribute('aria-labelledby')).toBe('history-detail-title');
      const d = flat(detail());
      expect(d).toContain('test-statement.xlsx');
      expect(d).toContain('Test Savings · HDFC · xlsx');
      expect(d).toContain('01 Mar 2026 to 31 Mar 2026');
      expect(d).toContain('10 new, 2 duplicates');
      expect(d).toContain('Failed');
      expect(d).toContain('Imported with breaks (3)');
      expect(d).toContain('20 Oct 2026');
      expect(d).toContain('Kept (12.3 kB)');
    });

    it('gives the focus back to the row’s button when it closes', async () => {
      show([item()]);
      const open = rows()[0].querySelector<HTMLButtonElement>('button.open')!;
      open.focus();
      details();
      inDetail('Close')!.click();
      tick();
      await fixture.whenStable();
      expect(document.activeElement).toBe(open);
    });
  });

  describe('the stored file', () => {
    it('links to the download', () => {
      show([item({ id: 5 })]);
      details();
      const link = detail()!.querySelector<HTMLAnchorElement>('a[download]');
      expect(link?.getAttribute('href')).toBe('/api/imports/5/file');
      expect(link?.textContent).toContain('Download');
      expect(inDetail('Delete file')).toBeDefined();
    });

    it('says an import made before files were kept has none', () => {
      show([item({ file_size: null, file_stored: false })]);
      details();
      expect(detail()!.querySelector('a[download]')).toBeNull();
      expect(flat(detail())).toContain('No stored file');
      expect(inDetail('Delete file')).toBeUndefined();
    });

    it('says when the user deleted it', () => {
      show([item({ file_stored: false, file_deleted_at: '2026-10-22T10:00:00Z' })]);
      details();
      expect(detail()!.querySelector('a[download]')).toBeNull();
      expect(flat(detail())).toContain('File deleted 22 Oct 2026');
    });
  });

  describe('delete file', () => {
    beforeEach(() => show([item({ id: 4 })]));

    it('asks first, says what stays, and sends nothing yet', () => {
      choose('Delete file');
      expect(detail()).toBeNull(); // the details closed; the page asks
      expect(dialog()?.textContent).toContain('The statement file is deleted; its rows stay.');
      expect(dialog()?.textContent).toContain('test-statement.xlsx');
      http.expectNone('/api/imports/4/file?confirm=true');
    });

    it('cancels without sending', () => {
      choose('Delete file');
      button('Cancel')!.click();
      fixture.detectChanges();
      expect(dialog()).toBeNull();
    });

    it('deletes on confirm, refreshes the list and says what happened', () => {
      choose('Delete file');
      button('Delete the file')!.click();
      fixture.detectChanges();
      expect(button('Delete the file')!.disabled).toBe(true);
      const req = http.expectOne('/api/imports/4/file?confirm=true');
      expect(req.request.method).toBe('DELETE');
      req.flush({ imports_marked: 1, file_removed: true });
      reload([item({ id: 4, file_stored: false, file_deleted_at: '2026-10-22T10:00:00Z' })]);
      expect(dialog()).toBeNull();
      expect(root().querySelector('[aria-live="polite"]')?.textContent).toContain(
        'Deleted the stored file of test-statement.xlsx. Its rows stay.',
      );
      details();
      expect(flat(detail())).toContain('File deleted 22 Oct 2026');
    });

    it('shows why it failed and keeps the dialog open', () => {
      choose('Delete file');
      button('Delete the file')!.click();
      refuse(http.expectOne('/api/imports/4/file?confirm=true'), 'file_not_stored', 'The original file of this import is not stored.', 410);
      expect(dialog()?.textContent).toContain('is not stored');
      expect(button('Delete the file')!.disabled).toBe(false);
    });
  });

  describe('undo', () => {
    beforeEach(() => show([item({ id: 4 })]));

    // Choosing Undo asks what the undo would drop of the user's own choices before the panel can be confirmed.
    const open = (edits: Partial<UndoPreview> = {}) => {
      choose('Undo');
      http.expectOne('/api/imports/4/undo-preview').flush(undoPreview(edits));
      fixture.detectChanges();
    };
    const tickBox = () => dialog()?.querySelector<HTMLInputElement>('input[type="checkbox"]') ?? null;

    it('asks first and says what goes and what stays', () => {
      open();
      expect(dialog()?.textContent).toContain('Undo this import?');
      expect(dialog()?.textContent).toContain('removes the rows only this import added');
      expect(dialog()?.textContent).toContain('The import stays in the history, marked undone');
      http.expectNone('/api/imports/4/undo');
    });

    it('undoes on confirm, refreshes and reports the counts', () => {
      open();
      button('Undo import')!.click();
      fixture.detectChanges();
      const req = http.expectOne('/api/imports/4/undo');
      expect(req.request.method).toBe('POST');
      req.flush(undoResult({ rows_removed: 8, rows_kept: 2 }));
      reload([item({ id: 4, status: 'undone', undone_at: '2026-10-22T10:00:00Z' })]);
      expect(dialog()).toBeNull();
      const live = root().querySelector('[aria-live="polite"]')?.textContent ?? '';
      expect(live).toContain('Undone test-statement.xlsx: 8 rows removed');
      expect(live).toContain('2 kept because another import has them');
      expect(rows()[0].textContent).toContain('Undone 22 Oct 2026');
    });

    it('asks about unlinking when confirmed transfers use the rows, then undoes with the flag', () => {
      open();
      button('Undo import')!.click();
      refuse(
        http.expectOne('/api/imports/4/undo'),
        'confirmed_links',
        '2 confirmed transfers use rows from this import. Unlink them to undo it.',
        409,
      );
      expect(dialog()?.textContent).toContain('2 confirmed transfers use rows from this import');
      expect(dialog()?.textContent).toContain('Unlink them and undo?');
      expect(button('Undo import')).toBeUndefined();
      button('Unlink and undo')!.click();
      fixture.detectChanges();
      const req = http.expectOne((r) => r.url === '/api/imports/4/undo');
      expect(req.request.params.get('unlink_transfers')).toBe('true');
      req.flush(undoResult({ rows_removed: 10, confirmed_links_removed: 2 }));
      reload([item({ id: 4, status: 'undone', undone_at: '2026-10-22T10:00:00Z' })]);
      expect(root().querySelector('[aria-live="polite"]')?.textContent).toContain('2 confirmed transfers unlinked');
    });

    it('does not unlink anything when the user cancels at that question', () => {
      open();
      button('Undo import')!.click();
      refuse(http.expectOne('/api/imports/4/undo'), 'confirmed_links', '1 confirmed transfer uses rows from this import. Unlink them to undo it.', 409);
      button('Cancel')!.click();
      fixture.detectChanges();
      expect(dialog()).toBeNull();
    });

    it('shows the reason for any other refusal', () => {
      open();
      button('Undo import')!.click();
      refuse(http.expectOne('/api/imports/4/undo'), 'already_undone', 'That import was already undone.', 409);
      expect(dialog()?.textContent).toContain('already undone');
      expect(button('Unlink and undo')).toBeUndefined();
    });

    describe('hand edits', () => {
      const edited = { manual_category_rows: 2, note_rows: 1, manual_person_rows: 1, rows_edited: 3, rejected_pairs: 2 };

      it('says how many hand-edited rows and rejected pairs would be lost, and keeps Undo off until ticked', () => {
        open(edited);
        expect(dialog()?.textContent).toContain('3 rows you edited by hand (category, note or person) will lose those edits');
        expect(dialog()?.textContent).toContain('2 transfer pairs you rejected will be forgotten');
        expect(button('Undo import')!.disabled).toBe(true);
        tickBox()!.click();
        fixture.detectChanges();
        expect(button('Undo import')!.disabled).toBe(false);
        tickBox()!.click();
        fixture.detectChanges();
        expect(button('Undo import')!.disabled).toBe(true);
      });

      it('uses the singular for one row and one pair', () => {
        open({ rows_edited: 1, manual_category_rows: 1, rejected_pairs: 1 });
        expect(dialog()?.textContent).toContain('1 row you edited by hand');
        expect(dialog()?.textContent).toContain('1 transfer pair you rejected will be forgotten');
      });

      it('sends the extra confirm once ticked', () => {
        open(edited);
        tickBox()!.click();
        fixture.detectChanges();
        button('Undo import')!.click();
        const req = http.expectOne((r) => r.url === '/api/imports/4/undo');
        expect(req.request.params.get('confirm_edits')).toBe('true');
        req.flush(undoResult());
        reload([item({ id: 4, status: 'undone', undone_at: '2026-10-22T10:00:00Z' })]);
      });

      it('keeps the tick through the question about unlinking', () => {
        open(edited);
        tickBox()!.click();
        fixture.detectChanges();
        button('Undo import')!.click();
        refuse(http.expectOne((r) => r.url === '/api/imports/4/undo'), 'confirmed_links', '1 confirmed transfer uses rows from this import. Unlink them to undo it.', 409);
        button('Unlink and undo')!.click();
        const req = http.expectOne((r) => r.url === '/api/imports/4/undo');
        expect(req.request.params.get('confirm_edits')).toBe('true');
        expect(req.request.params.get('unlink_transfers')).toBe('true');
        req.flush(undoResult());
        reload([item({ id: 4, status: 'undone', undone_at: '2026-10-22T10:00:00Z' })]);
      });

      it('shows no tick and sends no extra confirm when nothing would be lost', () => {
        open();
        expect(tickBox()).toBeNull();
        expect(dialog()?.textContent).not.toContain('you edited by hand');
        button('Undo import')!.click();
        const req = http.expectOne((r) => r.url === '/api/imports/4/undo');
        expect(req.request.params.has('confirm_edits')).toBe(false);
        req.flush(undoResult());
        reload([item({ id: 4, status: 'undone', undone_at: '2026-10-22T10:00:00Z' })]);
      });

      it('cannot be confirmed before the counts arrive, or when they cannot be read', () => {
        choose('Undo');
        expect(button('Undo import')!.disabled).toBe(true);
        refuse(http.expectOne('/api/imports/4/undo-preview'), 'import_not_found', 'That import does not exist.', 404);
        expect(dialog()?.textContent).toContain('That import does not exist.');
        expect(button('Undo import')!.disabled).toBe(true);
        expect(button('Cancel')).toBeDefined();
      });

      it('asks again when edits appear after the counts were read', () => {
        open();
        button('Undo import')!.click();
        refuse(http.expectOne('/api/imports/4/undo'), 'hand_edits', 'Undoing this import loses 1 row you edited by hand.', 409);
        http.expectOne('/api/imports/4/undo-preview').flush(undoPreview({ rows_edited: 1, manual_category_rows: 1 }));
        fixture.detectChanges();
        expect(dialog()?.textContent).toContain('1 row you edited by hand');
        expect(button('Undo import')!.disabled).toBe(true);
      });

      it('labels the tick', () => {
        open(edited);
        expect(tickBox()).not.toBeNull();
        expect(dialog()?.querySelector('label')?.textContent).toContain('I understand');
      });
    });

    it('opening Delete file instead replaces the undo dialog', () => {
      open();
      choose('Delete file');
      expect(root().querySelectorAll('[role="dialog"]').length).toBe(1);
      expect(dialog()?.textContent).toContain('The statement file is deleted');
    });
  });

  describe('coverage', () => {
    it('lists each account with the dates its statements cover', () => {
      show([item()], [coverage({ account_name: 'Test Savings', ranges: [{ period_from: '2026-01-01', period_to: '2026-03-31' }] })]);
      expect(text()).toContain('Statement coverage');
      expect(text()).toContain('Test Savings');
      expect(text()).toContain('01 Jan 2026 to 31 Mar 2026');
      expect(text()).toContain('No gaps');
    });

    it('folds an account to one line, closed while nothing needs a look', () => {
      show([item()], [coverage({ imports: 2, ranges: [{ period_from: '2026-01-01', period_to: '2026-03-31' }] })]);
      const fold = root().querySelector('details.fold')!;
      expect(fold.hasAttribute('open')).toBe(false);
      expect([...fold.querySelector('summary')!.children].map((c) => c.textContent?.trim()).join(' ')).toBe(
        'Test Savings 2 statements · covers 01 Jan 2026 to 31 Mar 2026 · no gaps',
      );
    });

    it('opens an account that has a gap or a jump, and counts them in its line', () => {
      show(
        [item()],
        [
          coverage({
            gaps: [{ period_from: '2026-02-01', period_to: '2026-02-28', days: 28, closing_paise: null, opening_paise: null, balances_match: null }],
          }),
        ],
      );
      const fold = root().querySelector('details.fold')!;
      expect(fold.hasAttribute('open')).toBe(true);
      expect(fold.querySelector('summary')?.textContent).toContain('1 to look at');
    });

    it('names a gap and says something is missing when the balances differ', () => {
      show(
        [item()],
        [
          coverage({
            ranges: [
              { period_from: '2026-01-01', period_to: '2026-01-31' },
              { period_from: '2026-03-01', period_to: '2026-03-31' },
            ],
            gaps: [
              { period_from: '2026-02-01', period_to: '2026-02-28', days: 28, closing_paise: 500_000, opening_paise: 650_000, balances_match: false },
            ],
          }),
        ],
      );
      expect(text()).toContain('No statement for 01 Feb 2026 to 28 Feb 2026 (28 days)');
      expect(text()).toContain('₹5,000.00');
      expect(text()).toContain('₹6,500.00');
      expect(text()).toContain('something is missing');
      expect(text()).not.toContain('No gaps');
    });

    it('says when a balance is unknown and the gap cannot be checked', () => {
      show(
        [item()],
        [coverage({ gaps: [{ period_from: '2026-02-01', period_to: '2026-02-01', days: 1, closing_paise: null, opening_paise: 650_000, balances_match: null }] })],
      );
      expect(text()).toContain('(1 day)');
      expect(text()).toContain('cannot be checked');
    });

    it('shows two statements that meet but whose balances do not', () => {
      show(
        [item()],
        [
          coverage({
            jumps: [
              { previous_import_id: 1, next_import_id: 2, previous_to: '2026-01-31', next_from: '2026-02-01', closing_paise: 500_000, opening_paise: 400_000 },
            ],
          }),
        ],
      );
      expect(text()).toContain('31 Jan 2026');
      expect(text()).toContain('01 Feb 2026');
      expect(text()).toContain('does not match');
      expect(text()).toContain('₹4,000.00');
    });

    it('has nothing to say about coverage before any dated statement', () => {
      show([item({ period_from: null, period_to: null })], []);
      expect(text()).not.toContain('Statement coverage');
    });
  });
});

describe('Import history, asked to undo an import by the address', () => {
  async function at(url: string, items: HistoryItem[]) {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: 'imports/history', component: ImportHistory }]),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
    const harness = await RouterTestingHarness.create(url);
    const http = TestBed.inject(HttpTestingController);
    http.expectOne('/api/imports').flush(items);
    http.expectOne('/api/imports/coverage').flush([]);
    await harness.fixture.whenStable();
    harness.detectChanges();
    return { http, root: harness.routeNativeElement as HTMLElement };
  }

  it('asks the usual undo question for that import and undoes nothing', async () => {
    const { http, root } = await at('/imports/history?undo=4', [item({ id: 4 })]);
    http.expectOne('/api/imports/4/undo-preview').flush(undoPreview());
    http.expectNone('/api/imports/4/undo');
    expect(root.querySelector('[role="dialog"]')?.textContent).toContain('Undo this import?');
    // Kept until the question is answered, so a page rebuilt under it asks again.
    expect(TestBed.inject(Router).url).toBe('/imports/history?undo=4');
    [...root.querySelectorAll('button')].find((b) => b.textContent?.trim() === 'Cancel')!.click();
    await new Promise((resolve) => setTimeout(resolve));
    expect(TestBed.inject(Router).url).toBe('/imports/history');
    http.verify();
  });

  it('says so when that import is already undone', async () => {
    const { http, root } = await at('/imports/history?undo=4', [
      item({ id: 4, status: 'undone', undone_at: '2026-10-22T10:00:00Z' }),
    ]);
    expect(root.querySelector('[role="dialog"]')).toBeNull();
    expect(root.textContent).toContain('already undone');
    await new Promise((resolve) => setTimeout(resolve));
    expect(TestBed.inject(Router).url).toBe('/imports/history');
    http.verify();
  });
});
