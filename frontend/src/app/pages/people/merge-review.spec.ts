import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  TestRequest,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { MergePreview, Party } from '../../models/party';
import { FRAME_CONFIG } from '../../shared/dialog-frame';
import { Snackbar } from '../../shared/snackbar';
import { buttonIn, flat, tick } from '../../testing/dialog-helpers';
import { party } from '../../testing/party-fixture';
import { txn } from '../../testing/transaction-fixture';
import { MergeReview, MergeReviewData } from './merge-review';

describe('Merge review', () => {
  let http: HttpTestingController;

  const source = () => party({ id: 5, name: 'Test Shop Old', count: 4, debit_paise: 39600 });
  const target = () => party({ id: 9, name: 'Test Shop', count: 9, debit_paise: 89100 });
  const kindLabel = (k: Party['kind']) => (k === 'person' ? 'Person' : 'Payee');

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    TestBed.inject(Dialog).closeAll();
    tick();
    http.verify();
  });

  const dlg = () => document.querySelector('app-merge-review') as HTMLElement;
  // A payee's rows are read by payee, a person's by the rows that name them as payee or as person.
  const rowsOf = (id: number, kind: Party['kind'] = 'merchant') =>
    http.expectOne(
      (r) =>
        r.url === '/api/transactions' &&
        r.params.get(kind === 'person' ? 'involving_id' : 'party_id') === String(id),
    );
  const page = (id: number, total: number, dates: string[]) => ({
    items: dates.map((d, i) =>
      txn({
        id: id * 100 + i,
        txn_date: d,
        payee_id: id,
        narration: `UPI-TEST SHOP-${d}`,
        amount_paise: 9900,
      }),
    ),
    total,
    limit: 3,
    offset: 0,
  });
  const NONE: MergePreview = { series_before: 0, series_after: 0, shared: [] };
  const SHARED: MergePreview = {
    series_before: 2,
    series_after: 1,
    shared: [
      {
        account_id: 1,
        account_name: 'Test Account One',
        direction: 'debit',
        cadence: 'monthly',
        amount_paise: 9900,
        source_status: 'confirmed',
        target_status: 'confirmed',
      },
    ],
  };

  function data(over: Partial<MergeReviewData> = {}): MergeReviewData {
    return {
      source: source(),
      target: target(),
      title: '“Test Shop Old” and “Test Shop” may be one business',
      why: 'Both are old payees of Test Shop.',
      kindLabel,
      ...over,
    };
  }

  // Opens the review and answers its reads.
  function open(preview: MergePreview | 'fail' = NONE, over: Partial<MergeReviewData> = {}) {
    const d = data(over);
    TestBed.inject(Dialog).open(MergeReview, { ...FRAME_CONFIG, data: d });
    tick();
    const p = http.expectOne('/api/parties/5/merge-preview?into=9');
    if (preview === 'fail') p.flush('down', { status: 500, statusText: 'Server Error' });
    else p.flush(preview);
    rowsOf(5, d.source.kind).flush(
      page(5, d.source.count, ['2025-12-23', '2025-11-23', '2025-10-23']),
    );
    rowsOf(9, d.target.kind).flush(
      page(9, d.target.count, ['2026-09-23', '2026-08-23', '2026-07-23']),
    );
    tick();
  }

  it('is a popup titled with the question, and says why it was offered', () => {
    open();
    expect(flat(dlg().closest('[role="dialog"]')!.querySelector('#dialog-frame-title'))).toBe(
      '“Test Shop Old” and “Test Shop” may be one business',
    );
    expect(flat(dlg())).toContain('Both are old payees of Test Shop.');
  });

  it('is a wide popup, so the two sides sit side by side', () => {
    open();
    expect(dlg().querySelector('app-dialog-frame.wide')).not.toBeNull();
    expect(dlg().querySelectorAll('.sides > .side').length).toBe(2);
  });

  it('keeps Confirm merge primary, Keep apart outlined and Cancel quiet', () => {
    open(NONE, { canKeepApart: true });
    expect(buttonIn(dlg(), 'Confirm merge')!.classList.contains('primary')).toBe(true);
    expect(buttonIn(dlg(), 'Keep apart')!.classList.contains('quiet')).toBe(false);
    expect(buttonIn(dlg(), 'Cancel')!.classList.contains('quiet')).toBe(true);
  });

  it('labels the sides and says which name stays, once', () => {
    open();
    const sides = [...dlg().querySelectorAll('.side')];
    expect(flat(sides[0].querySelector('.role'))).toBe('Merged away');
    expect(flat(sides[1].querySelector('.role'))).toBe('Stays');
    expect(flat(dlg().querySelector('.outcome'))).toBe(
      'Confirm merge moves everything on “Test Shop Old” to “Test Shop”, and “Test Shop” is the name that stays.',
    );
  });

  it('shows both sides with their type, row count, total and the newest rows', () => {
    open();
    const sides = [...dlg().querySelectorAll('.side')];
    expect(sides.map((s) => flat(s.querySelector('h3')))).toEqual(['Test Shop Old', 'Test Shop']);
    expect(flat(sides[0].querySelector('.meta'))).toBe('Payee · 4 rows · ₹396.00');
    expect(flat(sides[1].querySelector('.meta'))).toBe('Payee · 9 rows · ₹891.00');
    const first = [...sides[0].querySelectorAll('.lrow')].map((r) => flat(r));
    expect(first.length).toBe(3);
    expect(first[0]).toContain('23 Dec 2025');
    expect(first[0]).toContain('UPI-TEST SHOP-2025-12-23');
    expect(first[0]).toContain('₹99.00');
    expect(flat(sides[0])).toContain('and 1 more row');
    expect(flat(sides[1])).toContain('and 6 more rows');
  });

  it('asks for three rows of each payee, and changes nothing', () => {
    TestBed.inject(Dialog).open(MergeReview, { ...FRAME_CONFIG, data: data() });
    tick();
    const reads: TestRequest[] = [rowsOf(5), rowsOf(9)];
    expect(reads.map((r) => [r.request.method, r.request.params.get('limit')])).toEqual([
      ['GET', '3'],
      ['GET', '3'],
    ]);
    http.expectOne('/api/parties/5/merge-preview?into=9');
  });

  it('does not count rows it has not loaded yet', () => {
    TestBed.inject(Dialog).open(MergeReview, { ...FRAME_CONFIG, data: data() });
    tick();
    expect(flat(dlg())).not.toContain('more row');
    rowsOf(5).flush(page(5, 4, ['2025-12-23', '2025-11-23', '2025-10-23']));
    rowsOf(9).flush(page(9, 9, ['2026-09-23', '2026-08-23', '2026-07-23']));
    http.expectOne('/api/parties/5/merge-preview?into=9');
    tick();
    expect(flat(dlg())).toContain('and 1 more row');
  });

  describe('a person', () => {
    const person = (over = {}) =>
      party({ id: 5, kind: 'person', name: 'Test Person', count: 5, debit_paise: 49500, ...over });

    it('shows the newest rows given to them, and how many more there are', () => {
      open(NONE, {
        source: person(),
        target: person({ id: 9, name: 'Test Person Two', count: 3 }),
      });
      const sides = [...dlg().querySelectorAll('.side')];
      expect(flat(sides[0].querySelector('.meta'))).toBe('Person · 5 rows · ₹495.00');
      const rows = [...sides[0].querySelectorAll('.lrow')].map((r) => flat(r));
      expect(rows.length).toBe(3);
      expect(rows[0]).toContain('23 Dec 2025');
      expect(rows[0]).toContain('₹99.00');
      expect(flat(sides[0])).toContain('and 2 more rows');
      expect(flat(sides[1])).not.toContain('more');
    });

    it('asks for three rows by the person, with no payee filter', () => {
      TestBed.inject(Dialog).open(MergeReview, {
        ...FRAME_CONFIG,
        data: data({ source: person() }),
      });
      tick();
      const read = rowsOf(5, 'person');
      expect([read.request.params.get('limit'), read.request.params.get('offset')]).toEqual([
        '3',
        '0',
      ]);
      expect(read.request.params.has('party_id')).toBe(false);
      rowsOf(9);
      http.expectOne('/api/parties/5/merge-preview?into=9');
    });

    it('says so when their rows could not be loaded, and still lets the other side show', () => {
      TestBed.inject(Dialog).open(MergeReview, {
        ...FRAME_CONFIG,
        data: data({ source: person() }),
      });
      tick();
      http.expectOne('/api/parties/5/merge-preview?into=9').flush(NONE);
      rowsOf(5, 'person').flush('down', { status: 500, statusText: 'Server Error' });
      rowsOf(9).flush(page(9, 9, ['2026-09-23']));
      tick();
      const sides = [...dlg().querySelectorAll('.side')];
      expect(flat(sides[0].querySelector('[role="alert"]'))).toBe('The rows could not be loaded.');
      expect(sides[1].querySelectorAll('.lrow').length).toBe(1);
    });
  });

  describe('the recurring payments', () => {
    it('says there is no change when neither has one', () => {
      open(NONE);
      expect(flat(dlg().querySelector('.recprev'))).toContain('Recurring payments: no change');
      expect(dlg().querySelector('.recprev input[type="checkbox"]')).toBeNull();
      expect(buttonIn(dlg(), 'Confirm merge')!.disabled).toBe(false);
    });

    it('says how many there are before and after, and what is shared', () => {
      open(SHARED);
      const t = flat(dlg().querySelector('.recprev'));
      expect(t).toContain('Recurring payments: 2 become 1');
      expect(t).toContain('₹99.00 monthly');
      expect(t).toContain('Test Account One');
      expect(t).toContain('Your totals do not change.');
    });

    it('needs the yes to a shared recurring payment before it can be confirmed', () => {
      open(SHARED);
      const box = dlg().querySelector<HTMLInputElement>('.recprev input[type="checkbox"]')!;
      expect(flat(box.closest('label'))).toBe('Count them as one recurring payment');
      expect(buttonIn(dlg(), 'Confirm merge')!.disabled).toBe(true);
      box.click();
      tick();
      expect(buttonIn(dlg(), 'Confirm merge')!.disabled).toBe(false);
    });

    it('cannot be confirmed while the check failed, and offers to try it again', () => {
      open('fail');
      expect(flat(dlg().querySelector('[role="alert"]'))).toContain(
        'Could not check the recurring payments',
      );
      expect(buttonIn(dlg(), 'Confirm merge')!.disabled).toBe(true);
      buttonIn(dlg(), 'Try again')!.click();
      http.expectOne('/api/parties/5/merge-preview?into=9').flush(NONE);
      tick();
      expect(buttonIn(dlg(), 'Confirm merge')!.disabled).toBe(false);
    });
  });

  describe('Keep apart', () => {
    it('is offered only when the app made the offer, not when the user chose the pair', () => {
      open();
      expect(buttonIn(dlg(), 'Keep apart')).toBeUndefined();
      TestBed.inject(Dialog).closeAll();
      tick();
      open(NONE, { canKeepApart: true });
      expect(buttonIn(dlg(), 'Keep apart')).not.toBeUndefined();
    });

    it('remembers the pair, closes, says so and offers Undo that offers the pair again', () => {
      open(NONE, { canKeepApart: true });
      buttonIn(dlg(), 'Keep apart')!.click();
      const req = http.expectOne('/api/parties/5/keep-apart');
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual({ other: 9 });
      req.flush({ id: 5, other: 9 });
      tick();
      expect(document.querySelector('app-merge-review')).toBeNull();
      const bar = TestBed.inject(Snackbar);
      expect(bar.current()?.text).toBe(
        'Kept apart. “Test Shop Old” and “Test Shop” will not be offered again.',
      );
      bar.undo();
      const undo = http.expectOne('/api/parties/5/keep-apart/9');
      expect(undo.request.method).toBe('DELETE');
      undo.flush({ id: 5, other: 9 });
      expect(bar.current()?.text).toBe(
        'Taken back. “Test Shop Old” and “Test Shop” may be offered again.',
      );
    });

    it('merges nothing', () => {
      open(NONE, { canKeepApart: true });
      buttonIn(dlg(), 'Keep apart')!.click();
      http.expectOne('/api/parties/5/keep-apart').flush({ id: 5, other: 9 });
      http.expectNone('/api/parties/5/merge');
    });

    it('stays open and says why when the server refuses, and nothing else can be pressed meanwhile', () => {
      open(NONE, { canKeepApart: true });
      buttonIn(dlg(), 'Keep apart')!.click();
      tick();
      expect(buttonIn(dlg(), 'Keep apart')!.disabled).toBe(true);
      expect(buttonIn(dlg(), 'Confirm merge')!.disabled).toBe(true);
      http.expectOne('/api/parties/5/keep-apart').flush(
        {
          detail: { code: 'marked_as_yours', message: 'A payee marked as yours is not merged.' },
        },
        { status: 409, statusText: 'Conflict' },
      );
      tick();
      expect(flat(dlg().querySelector('[role="alert"]'))).toContain(
        'A payee marked as yours is not merged.',
      );
      expect(buttonIn(dlg(), 'Keep apart')!.disabled).toBe(false);
    });
  });

  describe('Confirm merge', () => {
    it('merges, closes, says so and offers Undo that brings the payee back', () => {
      open();
      buttonIn(dlg(), 'Confirm merge')!.click();
      const req = http.expectOne('/api/parties/5/merge');
      expect(req.request.body).toEqual({ into: 9 });
      req.flush({ ...target(), count: 13, merge_id: 4 });
      tick();
      expect(document.querySelector('app-merge-review')).toBeNull();
      const bar = TestBed.inject(Snackbar);
      expect(bar.current()?.text).toBe('Merged Test Shop Old into Test Shop.');
      bar.undo();
      const undo = http.expectOne('/api/parties/merges/4/undo');
      expect(undo.request.method).toBe('POST');
      undo.flush({ source_id: 5, restored: 4, kept: [] });
      http.expectOne('/api/parties').flush({ items: [] });
      expect(bar.current()?.text).toBe('Merge undone.');
    });

    it('sends the yes to a shared recurring payment', () => {
      open(SHARED);
      dlg().querySelector<HTMLInputElement>('.recprev input[type="checkbox"]')!.click();
      tick();
      buttonIn(dlg(), 'Confirm merge')!.click();
      const req = http.expectOne('/api/parties/5/merge');
      expect(req.request.body).toEqual({ into: 9, accept_shared_series: true });
      req.flush({ ...target(), merge_id: 4 });
    });

    it('stays open and says why when the server refuses', () => {
      open();
      buttonIn(dlg(), 'Confirm merge')!.click();
      http
        .expectOne('/api/parties/5/merge')
        .flush(
          { detail: { code: 'series_clash', message: 'Both have the same recurring payment.' } },
          { status: 409, statusText: 'Conflict' },
        );
      tick();
      expect(flat(dlg().querySelector('[role="alert"]'))).toContain(
        'Both have the same recurring payment.',
      );
      expect(buttonIn(dlg(), 'Confirm merge')!.disabled).toBe(false);
    });

    it('does nothing until Confirm merge is pressed', () => {
      open();
      http.expectNone('/api/parties/5/merge');
    });
  });

  it('closes with Cancel and merges nothing', () => {
    open();
    buttonIn(dlg(), 'Cancel')!.click();
    tick();
    expect(document.querySelector('app-merge-review')).toBeNull();
    http.expectNone('/api/parties/5/merge');
  });
});
