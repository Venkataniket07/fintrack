import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { vi } from 'vitest';
import { PartiesService } from '../../parties.service';
import { FRAME_CONFIG } from '../../shared/dialog-frame';
import { Snackbar } from '../../shared/snackbar';
import { buttonIn, flat, tick, type } from '../../testing/dialog-helpers';
import { party } from '../../testing/party-fixture';
import { AddPerson } from './add-person';

describe('Add person', () => {
  let http: HttpTestingController;
  let svc: PartiesService;

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    svc = TestBed.inject(PartiesService);
    svc.parties.set([
      party({ id: 9, kind: 'self', name: 'Self' }),
      party({ id: 4, kind: 'institution', name: 'Test Bank', count: 1 }),
      party({ id: 2, kind: 'person', name: 'Test Person One', count: 2 }),
      party({ id: 1, name: 'Test Shop', count: 4 }),
    ]);
  });

  afterEach(() => {
    TestBed.inject(Dialog).closeAll();
    tick();
    http.verify();
    vi.useRealTimers();
  });

  const dlg = () => document.querySelector('app-add-person') as HTMLElement;
  const titleOf = () =>
    flat(dlg().closest('[role="dialog"]')!.querySelector('#dialog-frame-title'));
  const input = (id: string) => dlg().querySelector<HTMLInputElement>(`#${id}`)!;
  const add = () => buttonIn(dlg(), 'Add person')!;
  const link = () => buttonIn(dlg(), 'Link payees')!;
  const payeeRows = () => [...dlg().querySelectorAll('.payee-list li')];
  const payeeBox = (name: string) =>
    payeeRows()
      .find((r) => flat(r).includes(name))!
      .querySelector<HTMLInputElement>('input[type="checkbox"]')!;
  const pause = () => vi.advanceTimersByTime(300);

  function open() {
    TestBed.inject(Dialog).open(AddPerson, { ...FRAME_CONFIG });
    tick();
  }

  const created = (id = 7, name = 'Test New Person') =>
    http
      .expectOne('/api/people')
      .flush({ id, name, count: 0 }, { status: 201, statusText: 'Created' });

  // The first step done: the person is added and the picker is showing.
  function addAndPick(name = 'Test New Person') {
    open();
    type(input('new-person-name'), name);
    add().click();
    created();
    tick();
  }

  const linkRow = (id: number, payeeId: number, handSet = false) => ({
    id,
    payee_id: payeeId,
    payee_name: `Test Payee ${payeeId}`,
    txn_date: '2026-02-03',
    direction: 'debit',
    amount_paise: 9900,
    narration: `UPI-TEST ${payeeId}`,
    person_id: null,
    person_name: null,
    hand_set: handSet,
  });
  const saved = (linked: number, saveId: number | null = 3) => ({
    save_id: saveId,
    linked,
    already: 0,
    skipped_hand_set: 0,
    owners_set: 1,
  });

  describe('the first step', () => {
    it('is a popup titled Add person with a labelled name field, a placeholder and a Close button', () => {
      open();
      expect(titleOf()).toBe('Add person');
      expect(dlg().querySelector('label[for="new-person-name"]')?.textContent?.trim()).toBe('Name');
      expect(input('new-person-name').placeholder).toBe('For example, Neha Sharma');
      expect(
        dlg().closest('[role="dialog"]')!.querySelector('button[aria-label="Close"]'),
      ).not.toBeNull();
    });

    it('asks only for the name, and offers to pick the payees next, ticked', () => {
      open();
      const pick = dlg().querySelector<HTMLInputElement>('input[type="checkbox"]')!;
      expect(flat(pick.closest('label'))).toBe('Pick the payees that are this person next');
      expect(pick.checked).toBe(true);
      expect(dlg().querySelector('fieldset, legend')).toBeNull();
      expect(dlg().querySelector('.payee-list')).toBeNull();
    });

    it('has a primary Add person and a quiet Cancel', () => {
      open();
      expect(add().classList.contains('primary')).toBe(true);
      expect(buttonIn(dlg(), 'Cancel')!.classList.contains('quiet')).toBe(true);
    });

    it('cannot add a person without a name', () => {
      open();
      expect(add().disabled).toBe(true);
      type(input('new-person-name'), '   ');
      expect(add().disabled).toBe(true);
      type(input('new-person-name'), 'Test New Person');
      expect(add().disabled).toBe(false);
    });

    it('adds a person with the payees step skipped: one request, closed, and the page notice says so', () => {
      open();
      type(input('new-person-name'), '  Test New Person ');
      dlg().querySelector<HTMLInputElement>('input[type="checkbox"]')!.click();
      add().click();
      const req = http.expectOne('/api/people');
      expect(req.request.body).toEqual({ name: 'Test New Person' });
      req.flush(
        { id: 7, name: 'Test New Person', count: 0 },
        { status: 201, statusText: 'Created' },
      );
      tick();
      expect(document.querySelector('app-add-person')).toBeNull();
      expect(svc.notice()).toBe('Added Test New Person.');
    });

    it('submits with Enter', () => {
      open();
      type(input('new-person-name'), 'Test New Person');
      input('new-person-name').form!.dispatchEvent(new Event('submit', { cancelable: true }));
      created();
    });

    it('stays open and says why when the name is refused, and goes no further', () => {
      open();
      type(input('new-person-name'), 'x');
      add().click();
      http
        .expectOne('/api/people')
        .flush(
          { detail: { code: 'bad_name', message: 'A name can be up to 100 characters.' } },
          { status: 400, statusText: 'Bad Request' },
        );
      tick();
      expect(flat(dlg().querySelector('[role="alert"]'))).toBe(
        'A name can be up to 100 characters.',
      );
      expect(add().disabled).toBe(false);
      expect(titleOf()).toBe('Add person');
    });

    it('closes with Cancel and sends nothing', () => {
      open();
      type(input('new-person-name'), 'Test New Person');
      buttonIn(dlg(), 'Cancel')!.click();
      tick();
      expect(document.querySelector('app-add-person')).toBeNull();
      http.expectNone('/api/people');
    });
  });

  describe('the second step: payees to link', () => {
    it('follows the first in the same popup, titled for the person, with no name field', () => {
      addAndPick();
      expect(titleOf()).toBe('Link payees to Test New Person');
      expect(dlg().querySelector('#new-person-name')).toBeNull();
      expect(dlg().querySelector('fieldset, legend')).toBeNull();
      expect(buttonIn(dlg(), 'Not now')!.classList.contains('quiet')).toBe(true);
    });

    it('lists the payees, institutions too, and never a person or you', () => {
      addAndPick();
      expect(payeeRows().map((r) => flat(r.querySelector('label')))).toEqual([
        'Test Bank · 1 row',
        'Test Shop · 4 rows',
      ]);
      const search = input('payee-search');
      expect(search.placeholder).toBe('Search payees by name, UPI ID or narration');
      expect(search.getAttribute('aria-label')).toBe('Search payees by name, UPI ID or narration');
    });

    it('searches by name, UPI ID or narration once typing stops, and shows what the API found', () => {
      addAndPick();
      type(input('payee-search'), 'paint');
      http.expectNone((r) => r.url === '/api/parties' && r.params.has('q'));
      pause();
      http
        .expectOne((r) => r.url === '/api/parties' && r.params.get('q') === 'paint')
        .flush({
          items: [
            party({ id: 5, name: 'Test Hardware', count: 3 }),
            party({ id: 2, kind: 'person', name: 'Test Person One' }),
          ],
        });
      tick();
      expect(payeeRows().map((r) => flat(r.querySelector('label')))).toEqual([
        'Test Hardware · 3 rows',
      ]);
    });

    it('says when nothing matches, and goes back to the full list when the search is cleared', () => {
      addAndPick();
      type(input('payee-search'), 'zzz');
      pause();
      http.expectOne((r) => r.params.get('q') === 'zzz').flush({ items: [] });
      tick();
      expect(flat(dlg().querySelector('.payee-none'))).toBe('No payee matches.');
      type(input('payee-search'), '');
      pause();
      tick();
      expect(payeeRows().length).toBe(2);
    });

    it('keeps a ticked payee ticked and listed while the search changes', () => {
      addAndPick();
      payeeBox('Test Shop').click();
      tick();
      type(input('payee-search'), 'paint');
      pause();
      http
        .expectOne((r) => r.params.get('q') === 'paint')
        .flush({ items: [party({ id: 5, name: 'Test Hardware', count: 3 })] });
      tick();
      expect(flat(dlg().querySelector('.chosen'))).toContain('Test Shop');
      expect(flat(dlg().querySelector('.chosen'))).toContain('1 payee will be linked');
    });

    it('needs a payee ticked before it can link', () => {
      addAndPick();
      expect(link().disabled).toBe(true);
      payeeBox('Test Shop').click();
      tick();
      expect(link().disabled).toBe(false);
    });

    it('gives the person every row of the ticked payees, and offers Undo', () => {
      addAndPick();
      payeeBox('Test Shop').click();
      payeeBox('Test Bank').click();
      tick();
      link().click();
      http
        .expectOne('/api/people/link-rows?payee=1&payee=4')
        .flush({ items: [linkRow(10, 1), linkRow(11, 1), linkRow(12, 4)] });
      const save = http.expectOne('/api/people/links');
      expect(save.request.body).toEqual({ person_id: 7, txn_ids: [10, 11, 12] });
      save.flush(saved(3));
      http.expectOne('/api/parties').flush({ items: [] });
      tick();
      expect(document.querySelector('app-add-person')).toBeNull();
      const bar = TestBed.inject(Snackbar);
      expect(bar.current()?.text).toBe('Added Test New Person and linked 3 rows from 2 payees.');
      bar.undo();
      http.expectOne('/api/people/links/3/undo').flush({ restored: 3, kept: 0, owners_removed: 1 });
      http.expectOne('/api/parties').flush({ items: [] });
      expect(bar.current()?.text).toBe('Link undone.');
    });

    it('leaves out a row whose person the user chose by hand, and says how many', () => {
      addAndPick();
      payeeBox('Test Shop').click();
      tick();
      link().click();
      http
        .expectOne('/api/people/link-rows?payee=1')
        .flush({ items: [linkRow(10, 1), linkRow(11, 1, true)] });
      const save = http.expectOne('/api/people/links');
      expect(save.request.body).toEqual({ person_id: 7, txn_ids: [10] });
      save.flush({ ...saved(1), skipped_hand_set: 0 });
      http.expectOne('/api/parties').flush({ items: [] });
      expect(TestBed.inject(Snackbar).current()?.text).toBe(
        'Added Test New Person and linked 1 row from 1 payee. 1 row you set by hand was left alone.',
      );
    });

    it('does not save when every row was set by hand', () => {
      addAndPick();
      payeeBox('Test Shop').click();
      tick();
      link().click();
      http.expectOne('/api/people/link-rows?payee=1').flush({ items: [linkRow(11, 1, true)] });
      http.expectNone('/api/people/links');
      expect(TestBed.inject(Snackbar).current()?.text).toBe(
        'Added Test New Person. Every row of those payees was set by hand, so none was linked.',
      );
    });

    it('links the payees to the person who was already there, when the name matches', () => {
      open();
      type(input('new-person-name'), 'test new person');
      add().click();
      http
        .expectOne('/api/people')
        .flush({ id: 2, name: 'Test Person One', count: 2 }, { status: 200, statusText: 'OK' });
      tick();
      expect(titleOf()).toBe('Link payees to Test Person One');
      payeeBox('Test Shop').click();
      tick();
      link().click();
      http.expectOne('/api/people/link-rows?payee=1').flush({ items: [linkRow(10, 1)] });
      expect(http.expectOne('/api/people/links').request.body).toEqual({
        person_id: 2,
        txn_ids: [10],
      });
    });

    it('asks before owning the UPI IDs of rows left over, and sends the answer given', () => {
      addAndPick();
      payeeBox('Test Shop').click();
      tick();
      link().click();
      http.expectOne('/api/people/link-rows?payee=1').flush({ items: [linkRow(10, 1)] });
      http
        .expectOne('/api/people/links')
        .flush(
          { detail: { code: 'unticked_rows', message: 'More rows.', count: 3 } },
          { status: 409, statusText: 'Conflict' },
        );
      tick();
      expect(flat(dlg().querySelector('.ask'))).toContain('3 more rows use the same UPI IDs');
      buttonIn(dlg(), 'Yes, link them too from now on')!.click();
      const again = http.expectOne('/api/people/links');
      expect(again.request.body).toEqual({ person_id: 7, txn_ids: [10], link_future: true });
      http.expectNone('/api/people');
      again.flush(saved(1));
      http.expectOne('/api/parties').flush({ items: [] });
    });

    it('sends false when the answer is no', () => {
      addAndPick();
      payeeBox('Test Shop').click();
      tick();
      link().click();
      http.expectOne('/api/people/link-rows?payee=1').flush({ items: [linkRow(10, 1)] });
      http
        .expectOne('/api/people/links')
        .flush(
          { detail: { code: 'unticked_rows', message: 'More rows.', count: 1 } },
          { status: 409, statusText: 'Conflict' },
        );
      tick();
      buttonIn(dlg(), 'No, only these rows')!.click();
      expect(http.expectOne('/api/people/links').request.body).toEqual({
        person_id: 7,
        txn_ids: [10],
        link_future: false,
      });
    });

    it('keeps the person it made when linking fails, and does not add them again on a retry', () => {
      addAndPick();
      payeeBox('Test Shop').click();
      tick();
      link().click();
      http
        .expectOne('/api/people/link-rows?payee=1')
        .flush('down', { status: 500, statusText: 'Server Error' });
      tick();
      expect(flat(dlg().querySelector('[role="alert"]'))).toContain(
        'Test New Person was added, but their payees could not be linked',
      );
      link().click();
      http.expectNone('/api/people');
      http.expectOne('/api/people/link-rows?payee=1').flush({ items: [linkRow(10, 1)] });
      http.expectOne('/api/people/links').flush(saved(1));
      http.expectOne('/api/parties').flush({ items: [] });
    });

    it('closes with Not now and leaves the person added, with nothing linked', () => {
      addAndPick();
      buttonIn(dlg(), 'Not now')!.click();
      tick();
      expect(document.querySelector('app-add-person')).toBeNull();
      http.expectNone('/api/people/links');
    });
  });

  describe('for a person who is already there', () => {
    function openFor() {
      TestBed.inject(Dialog).open(AddPerson, {
        ...FRAME_CONFIG,
        data: { person: party({ id: 2, kind: 'person', name: 'Test Person One', count: 2 }) },
      });
      tick();
    }

    it('starts at the payees: titled for the person, no name field, and the button says Link payees', () => {
      openFor();
      expect(titleOf()).toBe('Link payees to Test Person One');
      expect(dlg().querySelector('#new-person-name')).toBeNull();
      expect(link()).toBeDefined();
      expect(buttonIn(dlg(), 'Add person')).toBeUndefined();
      expect(buttonIn(dlg(), 'Cancel')!.classList.contains('quiet')).toBe(true);
    });

    it('does not add a person: it links the ticked payees to the one it was opened for, and says so', () => {
      openFor();
      payeeBox('Test Shop').click();
      tick();
      link().click();
      http.expectNone('/api/people');
      http
        .expectOne('/api/people/link-rows?payee=1')
        .flush({ items: [linkRow(10, 1), linkRow(11, 1)] });
      const save = http.expectOne('/api/people/links');
      expect(save.request.body).toEqual({ person_id: 2, txn_ids: [10, 11] });
      save.flush(saved(2));
      http.expectOne('/api/parties').flush({ items: [] });
      tick();
      expect(document.querySelector('app-add-person')).toBeNull();
      expect(TestBed.inject(Snackbar).current()?.text).toBe(
        'Linked 2 rows from 1 payee to Test Person One.',
      );
    });
  });
});
