import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { NameSuggestion } from '../../models/person';
import { FRAME_CONFIG } from '../../shared/dialog-frame';
import { Snackbar } from '../../shared/snackbar';
import { buttonIn, flat, tick } from '../../testing/dialog-helpers';
import { party } from '../../testing/party-fixture';
import { NameMatches, NameMatchesData } from './name-matches';

describe('Name matches', () => {
  let http: HttpTestingController;
  const amy = () => party({ id: 2, kind: 'person', name: 'Amy Test', count: 3 });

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

  const dlg = () => document.querySelector('app-name-matches') as HTMLElement;
  const rowsShown = () => [...dlg().querySelectorAll('.match')];
  const boxes = () => [
    ...dlg().querySelectorAll<HTMLInputElement>('.match input[type="checkbox"]'),
  ];
  const bar = () => TestBed.inject(Snackbar);

  const one = (id: number, over: Partial<NameSuggestion> = {}): NameSuggestion => ({
    id,
    payee_id: 1,
    payee_name: 'Test Payee',
    txn_date: `2026-02-${String(id).padStart(2, '0')}`,
    direction: 'debit',
    amount_paise: 9900 + id,
    narration: `UPI-AMY TEST-REF${id}`,
    matched: 'name',
    ...over,
  });
  const page = (items: NameSuggestion[], total = items.length) => ({ items, total });
  const asked = (offset = 0) =>
    http.expectOne(
      (r) =>
        r.url === '/api/people/2/name-suggestions' && r.params.get('offset') === String(offset),
    );

  function open(
    answer: ReturnType<typeof page> | 'fail' = page([one(3), one(2, { matched: 'linked_row' })]),
  ) {
    const data: NameMatchesData = { person: amy() };
    TestBed.inject(Dialog).open<boolean>(NameMatches, { ...FRAME_CONFIG, data });
    tick();
    const req = asked();
    if (answer === 'fail') req.flush('down', { status: 500, statusText: 'Server Error' });
    else req.flush(answer);
    tick();
  }

  it('is titled with the person and lists each row with its date, amount, narration and why', () => {
    open();
    expect(flat(dlg().closest('[role="dialog"]')!.querySelector('#dialog-frame-title'))).toBe(
      'Rows that carry Amy Test’s name',
    );
    const first = flat(rowsShown()[0]);
    expect(first).toContain('03 Feb 2026');
    expect(first).toContain('UPI-AMY TEST-REF3');
    expect(first).toContain('₹99.03');
    expect(first).toContain('Same name as the person');
    expect(flat(rowsShown()[1])).toContain('Same name as a row already given to them');
  });

  it('changes nothing by being opened', () => {
    open();
    http.expectNone('/api/people/links');
  });

  it('ticks nothing for you, and cannot link until a row is ticked', () => {
    open();
    expect(boxes().every((b) => !b.checked)).toBe(true);
    expect(buttonIn(dlg(), 'Link ticked rows')!.disabled).toBe(true);
  });

  it('counts the ticked rows on the button', () => {
    open();
    boxes()[0].click();
    tick();
    expect(buttonIn(dlg(), 'Link 1 row')!.disabled).toBe(false);
    boxes()[1].click();
    tick();
    expect(buttonIn(dlg(), 'Link 2 rows')).not.toBeUndefined();
  });

  it('ticks every row shown with one button, and clears them with another click', () => {
    open();
    buttonIn(dlg(), 'Tick all shown')!.click();
    tick();
    expect(boxes().every((b) => b.checked)).toBe(true);
    buttonIn(dlg(), 'Clear ticks')!.click();
    tick();
    expect(boxes().every((b) => !b.checked)).toBe(true);
  });

  it('says so when no row carries the name', () => {
    open(page([]));
    expect(flat(dlg())).toContain('No row carries this name.');
    expect(buttonIn(dlg(), 'Tick all shown')).toBeUndefined();
  });

  it('shows a plain error with a working retry', () => {
    open('fail');
    expect(flat(dlg().querySelector('[role="alert"]'))).toContain('Could not load the rows');
    buttonIn(dlg(), 'Try again')!.click();
    asked().flush(page([one(3)]));
    tick();
    expect(rowsShown().length).toBe(1);
  });

  it('shows more rows on request, after the ones already shown, and keeps the ticks', () => {
    open(page([one(5), one(4)], 3));
    expect(flat(dlg())).toContain('Showing 2 of 3');
    boxes()[0].click();
    tick();
    buttonIn(dlg(), 'Show more')!.click();
    asked(2).flush(page([one(3)], 3));
    tick();
    expect(rowsShown().length).toBe(3);
    expect(boxes().map((b) => b.checked)).toEqual([true, false, false]);
    expect(buttonIn(dlg(), 'Show more')).toBeUndefined();
  });

  describe('linking', () => {
    it('sends the ticked rows to the person, closes, says so and offers Undo', () => {
      open();
      boxes()[1].click();
      tick();
      buttonIn(dlg(), 'Link 1 row')!.click();
      const req = http.expectOne('/api/people/links');
      expect(req.request.body).toEqual({ person_id: 2, txn_ids: [2] });
      req.flush({ save_id: 8, linked: 1, already: 0, skipped_hand_set: 0, owners_set: 0 });
      http.expectOne('/api/parties').flush({ items: [] });
      tick();
      expect(dlg()).toBeNull();
      expect(bar().current()?.text).toBe('Linked 1 row to Amy Test.');
      bar().undo();
      http.expectOne('/api/people/links/8/undo').flush({ restored: 1, kept: 0, owners_removed: 0 });
      http.expectOne('/api/parties').flush({ items: [] });
      expect(bar().current()?.text).toBe('Link undone.');
    });

    it('asks before linking future rows when rows with the same UPI ID were left unticked, and sends the answer', () => {
      open();
      boxes()[0].click();
      tick();
      buttonIn(dlg(), 'Link 1 row')!.click();
      http
        .expectOne('/api/people/links')
        .flush(
          { detail: { code: 'unticked_rows', message: 'x', count: 4 } },
          { status: 409, statusText: 'Conflict' },
        );
      tick();
      expect(flat(dlg().querySelector('.ask'))).toContain('4 more rows use the same UPI IDs');
      buttonIn(dlg(), 'No, only these rows')!.click();
      const again = http.expectOne('/api/people/links');
      expect(again.request.body).toEqual({ person_id: 2, txn_ids: [3], link_future: false });
      again.flush({ save_id: 9, linked: 1, already: 0, skipped_hand_set: 0, owners_set: 0 });
      http.expectOne('/api/parties').flush({ items: [] });
    });

    it('stays open and says why when the save is refused', () => {
      open();
      boxes()[0].click();
      tick();
      buttonIn(dlg(), 'Link 1 row')!.click();
      http
        .expectOne('/api/people/links')
        .flush(
          {
            detail: {
              code: 'unknown_rows',
              message: 'Some of those rows no longer exist. Reload the list.',
            },
          },
          { status: 409, statusText: 'Conflict' },
        );
      tick();
      expect(flat(dlg().querySelector('[role="alert"]'))).toContain(
        'Some of those rows no longer exist.',
      );
      expect(buttonIn(dlg(), 'Link 1 row')!.disabled).toBe(false);
    });

    it('says when a row was set by hand and left alone', () => {
      open();
      boxes()[0].click();
      tick();
      buttonIn(dlg(), 'Link 1 row')!.click();
      http
        .expectOne('/api/people/links')
        .flush({ save_id: null, linked: 0, already: 0, skipped_hand_set: 1, owners_set: 0 });
      http.expectOne('/api/parties').flush({ items: [] });
      tick();
      expect(bar().current()?.text).toBe(
        'Nothing was linked. 1 row you set by hand was left alone.',
      );
    });
  });
});
