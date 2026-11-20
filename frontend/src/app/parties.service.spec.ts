import { HttpErrorResponse, provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { vi } from 'vitest';
import { Party } from './models/party';
import { PartiesService, partyReason } from './parties.service';
import { PeopleService } from './people.service';
import { Snackbar } from './shared/snackbar';
import { party } from './testing/party-fixture';
import { WaitingService } from './waiting.service';

describe('PartiesService', () => {
  let http: HttpTestingController;
  let service: PartiesService;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    http = TestBed.inject(HttpTestingController);
    service = TestBed.inject(PartiesService);
  });

  afterEach(() => http.verify());

  const two = () => [
    party({ id: 1, name: 'Test Shop', count: 2, debit_paise: 300, aliases: 1 }),
    party({ id: 2, kind: 'person', name: 'Test Person', count: 1, debit_paise: 50, credit_paise: 70, aliases: 2 }),
  ];

  it('loads the parties from the relative API url', () => {
    service.load();
    expect(service.state()).toBe('loading');
    http.expectOne('/api/parties').flush({ items: two() });
    expect(service.state()).toBe('ready');
    expect(service.parties().map((p) => p.name)).toEqual(['Test Shop', 'Test Person']);
  });

  it('reports a failed load, and recovers on retry', () => {
    service.load();
    http.expectOne('/api/parties').flush('down', { status: 500, statusText: 'Server Error' });
    expect(service.state()).toBe('error');
    service.load();
    http.expectOne('/api/parties').flush({ items: [] });
    expect(service.state()).toBe('ready');
  });

  it('renames a party, keeps the list in name order and says so', () => {
    service.parties.set(two());
    service.rename(1, 'Alpha Shop').subscribe();
    const req = http.expectOne('/api/parties/1');
    expect(req.request.method).toBe('PATCH');
    expect(req.request.body).toEqual({ name: 'Alpha Shop' });
    req.flush({ ...two()[0], name: 'Alpha Shop' });
    expect(service.parties().map((p) => p.name)).toEqual(['Alpha Shop', 'Test Person']);
    expect(TestBed.inject(Snackbar).current()?.text ?? '').toBe('Renamed to Alpha Shop.');
  });

  it('merges: the source goes, the target is replaced by its new totals', () => {
    service.parties.set(two());
    service.merge(1, 2).subscribe();
    const req = http.expectOne('/api/parties/1/merge');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ into: 2 });
    req.flush({ ...two()[1], count: 3, debit_paise: 350, aliases: 3 });
    expect(service.parties().map((p) => [p.id, p.count, p.debit_paise, p.credit_paise])).toEqual([[2, 3, 350, 70]]);
    expect(TestBed.inject(Snackbar).current()?.text ?? '').toBe('Merged Test Shop into Test Person.');
  });

  it('leaves the list and the small note alone when a change is refused', () => {
    service.parties.set(two());
    let reason = '';
    service.rename(1, ' ').subscribe({ error: (e: HttpErrorResponse) => (reason = partyReason(e)) });
    http
      .expectOne('/api/parties/1')
      .flush({ detail: { code: 'bad_name', message: 'Type a name.' } }, { status: 400, statusText: 'Bad Request' });
    expect(reason).toBe('Type a name.');
    expect(service.parties()).toEqual(two());
    expect(TestBed.inject(Snackbar).current()?.text ?? '').toBe('');
  });

  it('gives a general reason when the server sent none', () => {
    expect(partyReason(new HttpErrorResponse({ status: 500 }))).toBe('Could not save that. Try again.');
  });

  it('reloads the people a row can be given once they were loaded, so none is stale', () => {
    const people = TestBed.inject(PeopleService);
    people.state.set('ready');
    service.parties.set(two());
    service.merge(1, 2).subscribe();
    http.expectOne('/api/parties/1/merge').flush(two()[1]);
    http.expectOne('/api/people').flush({ items: [] });
  });

  describe('merge offers', () => {
    const offer = (sourceId: number, targetId: number) => ({
      business_key: 'test_shop',
      business_name: 'Test Shop',
      source: party({ id: sourceId, name: `Test Shop Old ${sourceId}`, count: 3 }),
      target: party({ id: targetId, name: 'Test Shop', count: 9 }),
      score: 80,
      reasons: [{ points: 80, text: 'Both are old payees of Test Shop' }],
    });

    it('loads the payees that may be one business, from the same-business route', () => {
      service.loadOffers();
      http.expectOne('/api/parties/same-business').flush({ items: [offer(5, 9), offer(6, 9)] });
      http.expectOne('/api/parties/similar-names').flush({ items: [] });
      expect(service.offers().map((o) => o.source.id)).toEqual([5, 6]);
      expect(service.offersState()).toBe('ready');
    });

    it('adds the payees whose names fit, after the business offers, from the similar-names route', () => {
      service.loadOffers();
      http.expectOne('/api/parties/same-business').flush({ items: [offer(5, 9)] });
      http
        .expectOne('/api/parties/similar-names')
        .flush({ items: [{ level: 2, source: party({ id: 7, name: 'R Kumar' }), target: party({ id: 8, name: 'Ravi Kumar' }) }] });
      expect(service.offers().map((o) => o.source.id)).toEqual([5, 7]);
      expect(service.offers()[1]).toMatchObject({ level: 2 });
      expect(service.offersState()).toBe('ready');
    });

    it('shows no offers at all, and says so, when only the name offers cannot be loaded', () => {
      service.loadOffers();
      http.expectOne('/api/parties/same-business').flush({ items: [offer(5, 9)] });
      http.expectOne('/api/parties/similar-names').flush('down', { status: 500, statusText: 'Server Error' });
      expect(service.offers()).toEqual([]);
      expect(service.offersState()).toBe('error');
    });

    it('shows no offers, and says so, when they cannot be loaded', () => {
      service.loadOffers();
      http.expectOne('/api/parties/same-business').flush('down', { status: 500, statusText: 'Server Error' });
      http.expectOne('/api/parties/similar-names').flush({ items: [] });
      expect(service.offers()).toEqual([]);
      expect(service.offersState()).toBe('error');
    });

    it('asks what a merge would do to the recurring payments, and changes nothing', () => {
      let got: unknown;
      service.preview(5, 9).subscribe((p) => (got = p));
      const req = http.expectOne('/api/parties/5/merge-preview?into=9');
      expect(req.request.method).toBe('GET');
      req.flush({ series_before: 3, series_after: 2, shared: [] });
      expect(got).toEqual({ series_before: 3, series_after: 2, shared: [] });
    });

    it('sends the yes to a shared recurring payment only when it was given', () => {
      service.merge(5, 9, true).subscribe();
      const req = http.expectOne('/api/parties/5/merge');
      expect(req.request.body).toEqual({ into: 9, accept_shared_series: true });
      req.flush({ ...party({ id: 9 }), merge_id: 4 });
    });

    it('takes a merged payee out of the offers and loads them again', () => {
      service.parties.set([party({ id: 5 }), party({ id: 9 })]);
      service.offers.set([offer(5, 9), offer(6, 9)]);
      service.offersState.set('ready');
      service.merge(5, 9).subscribe();
      http.expectOne('/api/parties/5/merge').flush({ ...party({ id: 9 }), merge_id: 4 });
      expect(service.offers().map((o) => o.source.id)).toEqual([6]);
      http.expectOne('/api/parties/same-business').flush({ items: [offer(6, 9)] });
      http.expectOne('/api/parties/similar-names').flush({ items: [] });
    });

    it('keeps a pair apart: the offers for it go, the others stay, and the offers are read again', () => {
      service.offers.set([offer(5, 9), offer(6, 9)]);
      service.offersState.set('ready');
      service.keepApart(5, 9).subscribe();
      const req = http.expectOne('/api/parties/5/keep-apart');
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual({ other: 9 });
      expect(service.offers().length).toBe(2);
      req.flush({ id: 5, other: 9 });
      expect(service.offers().map((o) => o.source.id)).toEqual([6]);
      http.expectOne('/api/parties/same-business').flush({ items: [offer(6, 9)] });
      http.expectOne('/api/parties/similar-names').flush({ items: [] });
    });

    it('takes a kept-apart pair back, and reads the offers again so it is offered', () => {
      service.offersState.set('ready');
      service.undoKeepApart(5, 9).subscribe();
      const req = http.expectOne('/api/parties/5/keep-apart/9');
      expect(req.request.method).toBe('DELETE');
      req.flush({ id: 5, other: 9 });
      http.expectOne('/api/parties/same-business').flush({ items: [offer(5, 9)] });
      http.expectOne('/api/parties/similar-names').flush({ items: [] });
      expect(service.offers().length).toBe(1);
    });

    it('asks the sidebar to read its counts again after a merge, an undo, and a keep apart either way', () => {
      const waiting = TestBed.inject(WaitingService);
      const load = vi.spyOn(waiting, 'load');
      service.keepApart(5, 9).subscribe();
      http.expectOne('/api/parties/5/keep-apart').flush({ id: 5, other: 9 });
      service.undoKeepApart(5, 9).subscribe();
      http.expectOne('/api/parties/5/keep-apart/9').flush({ id: 5, other: 9 });
      service.merge(5, 9).subscribe();
      http.expectOne('/api/parties/5/merge').flush({ ...party({ id: 9 }), merge_id: 1 });
      service.undoMerge(1).subscribe();
      http.expectOne('/api/parties/merges/1/undo').flush({ source_id: 5, restored: 0, kept: [] });
      http.expectOne('/api/parties').flush({ items: [] });
      expect(load).toHaveBeenCalledTimes(4);
    });

    it('undoes a merge by its number, then reloads the list and the offers', () => {
      service.offersState.set('ready');
      service.undoMerge(4).subscribe();
      const req = http.expectOne('/api/parties/merges/4/undo');
      expect(req.request.method).toBe('POST');
      req.flush({ source_id: 5, restored: 7, kept: [] });
      http.expectOne('/api/parties').flush({ items: [] });
      http.expectOne('/api/parties/same-business').flush({ items: [offer(5, 9)] });
      http.expectOne('/api/parties/similar-names').flush({ items: [] });
      expect(service.offers().length).toBe(1);
    });
  });

  describe('adding a person', () => {
    it('posts the name and lists the new person, by name, with nothing yet', () => {
      service.parties.set(two());
      let got: unknown;
      service.addPerson('Alpha Person').subscribe((r) => (got = r));
      const req = http.expectOne('/api/people');
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual({ name: 'Alpha Person' });
      req.flush({ id: 7, name: 'Alpha Person', count: 0 }, { status: 201, statusText: 'Created' });
      expect(got).toMatchObject({ created: true, party: { id: 7, kind: 'person', name: 'Alpha Person' } });
      expect(service.parties().map((p) => p.name)).toEqual(['Alpha Person', 'Test Person', 'Test Shop']);
      expect(TestBed.inject(Snackbar).current()?.text ?? '').toBe('Added Alpha Person.');
    });

    it('does not list a name that was already there twice, and says so', () => {
      service.parties.set(two());
      let created = true;
      service.addPerson('test person').subscribe((r) => (created = r.created));
      http.expectOne('/api/people').flush({ id: 2, name: 'Test Person', count: 1 }, { status: 200, statusText: 'OK' });
      expect(created).toBe(false);
      expect(service.parties().length).toBe(2);
      expect(TestBed.inject(Snackbar).current()?.text ?? '').toBe('Test Person is already in your people.');
    });

    it('reloads the people a row can be given once they were loaded', () => {
      TestBed.inject(PeopleService).state.set('ready');
      service.addPerson('Alpha Person').subscribe();
      http.expectOne('/api/people').flush({ id: 7, name: 'Alpha Person', count: 0 }, { status: 201, statusText: 'Created' });
      http.expectOne('/api/people').flush({ items: [] });
    });

    it('leaves the list and the small note alone when it is refused', () => {
      service.parties.set(two());
      service.addPerson(' ').subscribe({ error: () => undefined });
      http
        .expectOne('/api/people')
        .flush({ detail: { code: 'bad_name', message: 'Type the person’s name.' } }, { status: 400, statusText: 'Bad Request' });
      expect(service.parties()).toEqual(two());
      expect(TestBed.inject(Snackbar).current()?.text ?? '').toBe('');
    });
  });

  describe('linking payees to a person', () => {
    const linkRow = (id: number, payeeId: number, handSet = false) => ({
      id,
      payee_id: payeeId,
      payee_name: `Test Payee ${payeeId}`,
      txn_date: '2026-02-03',
      direction: 'debit',
      amount_paise: 9900,
      narration: `UPI-TEST PAYEE ${payeeId}`,
      person_id: null,
      person_name: null,
      hand_set: handSet,
    });

    it('asks for the rows of the chosen payees, one query value each, and changes nothing', () => {
      let rows: unknown[] = [];
      service.linkRows([5, 9]).subscribe((r) => (rows = r));
      const req = http.expectOne('/api/people/link-rows?payee=5&payee=9');
      expect(req.request.method).toBe('GET');
      req.flush({ items: [linkRow(1, 5), linkRow(2, 9)] });
      expect(rows.length).toBe(2);
    });

    it('saves the ticked rows for a person, and sends the answer to the unticked-rows warning only when given', () => {
      service.saveLink(7, [1, 2]).subscribe();
      const first = http.expectOne('/api/people/links');
      expect(first.request.body).toEqual({ person_id: 7, txn_ids: [1, 2] });
      first.flush({ save_id: 3, linked: 2, already: 0, skipped_hand_set: 0, owners_set: 1 });
      http.expectOne('/api/parties').flush({ items: [] });

      service.saveLink(7, [1, 2], true).subscribe();
      const again = http.expectOne('/api/people/links');
      expect(again.request.body).toEqual({ person_id: 7, txn_ids: [1, 2], link_future: true });
      again.flush({ save_id: 4, linked: 2, already: 0, skipped_hand_set: 0, owners_set: 1 });
      http.expectOne('/api/parties').flush({ items: [] });
    });

    it('reloads the list after a save, since the person now has rows', () => {
      service.saveLink(7, [1]).subscribe();
      http.expectOne('/api/people/links').flush({ save_id: 3, linked: 1, already: 0, skipped_hand_set: 0, owners_set: 0 });
      http.expectOne('/api/parties').flush({ items: [party({ id: 7, kind: 'person', name: 'Test Person', count: 1 })] });
      expect(service.parties()[0].count).toBe(1);
    });

    it('does not reload the list when a save is refused', () => {
      service.saveLink(7, [1]).subscribe({ error: () => undefined });
      http
        .expectOne('/api/people/links')
        .flush({ detail: { code: 'unticked_rows', message: 'More rows.', count: 3 } }, { status: 409, statusText: 'Conflict' });
    });

    it('undoes a save by its number and reloads the list', () => {
      service.undoLink(3).subscribe();
      const req = http.expectOne('/api/people/links/3/undo');
      expect(req.request.method).toBe('POST');
      req.flush({ restored: 2, kept: 0, owners_removed: 1 });
      http.expectOne('/api/parties').flush({ items: [] });
    });
  });

  describe('searching', () => {
    it('asks the API for the parties that match the words, and does not touch the list on screen', () => {
      service.parties.set(two());
      let found: Party[] = [];
      service.search('paint tin').subscribe((r) => (found = r));
      const req = http.expectOne((r) => r.url === '/api/parties' && r.params.get('q') === 'paint tin');
      req.flush({ items: [two()[0]] });
      expect(found.map((p) => p.name)).toEqual(['Test Shop']);
      expect(service.parties()).toEqual(two());
    });

    it('sends no q for blank text', () => {
      service.search('   ').subscribe();
      const req = http.expectOne('/api/parties');
      expect(req.request.params.has('q')).toBe(false);
      req.flush({ items: [] });
    });
  });

  // The People page shows a skeleton for 'loading', so a change made on the page must not set it.
  describe('reading the list again after a change on the page', () => {
    beforeEach(() => {
      service.parties.set(two());
      service.state.set('ready');
    });

    const readsQuietly = () => {
      const req = http.expectOne('/api/parties');
      expect(service.state()).toBe('ready');
      expect(service.parties()).toHaveLength(2);
      return req;
    };

    it('keeps the list on screen while a saved link is read back', () => {
      service.saveLink(2, [1]).subscribe();
      http.expectOne('/api/people/links').flush({ save_id: 1, linked: 1, owners_added: 0, skipped: 0 });
      readsQuietly().flush({ items: [party({ id: 2, kind: 'person', name: 'Test Person', count: 5 })] });
      expect(service.parties().map((p) => p.count)).toEqual([5]);
    });

    it('keeps it while an undone link is read back', () => {
      service.undoLink(3).subscribe();
      http.expectOne('/api/people/links/3/undo').flush({ restored: 2, kept: 0, owners_removed: 1 });
      readsQuietly().flush({ items: two() });
    });

    it('keeps it while an undone merge is read back', () => {
      service.undoMerge(4).subscribe();
      http.expectOne('/api/parties/merges/4/undo').flush({ source_id: 5, restored: 7, kept: [] });
      readsQuietly().flush({ items: two() });
    });

    it('keeps it while a payee marked as yours is read back', () => {
      service.markMine(7).subscribe();
      http.expectOne({ method: 'POST', url: '/api/people/mine' }).flush({ save_id: 3 });
      http.expectOne('/api/people/mine').flush({ items: [] });
      readsQuietly().flush({ items: two() });
    });

    it('keeps the list, not an error page, when the quiet read fails', () => {
      service.undoLink(3).subscribe();
      http.expectOne('/api/people/links/3/undo').flush({ restored: 0, kept: 0, owners_removed: 0 });
      readsQuietly().flush('down', { status: 500, statusText: 'Server Error' });
      expect(service.state()).toBe('ready');
      expect(service.parties()).toHaveLength(2);
    });

    it('still shows the page loading when the page itself asks', () => {
      service.load();
      expect(service.state()).toBe('loading');
      http.expectOne('/api/parties').flush({ items: two() });
    });
  });

  describe('payees marked as yours', () => {
    const mine = (over = {}) => ({ payee_id: 7, payee_name: 'Test Shop One', save_id: 3, saved_at: '2026-10-22T08:00:00+00:00', ...over });

    it('loads the list newest first, and keeps it during a quiet load that fails', () => {
      service.loadMine();
      expect(service.mineState()).toBe('loading');
      http.expectOne('/api/people/mine').flush({ items: [mine()] });
      expect(service.mineState()).toBe('ready');
      expect(service.mine().map((m) => m.payee_name)).toEqual(['Test Shop One']);
      service.loadMine(true);
      http.expectOne('/api/people/mine').flush('down', { status: 500, statusText: 'Server Error' });
      expect(service.mineState()).toBe('ready');
      expect(service.mine().length).toBe(1);
    });

    it('says error when a normal load fails', () => {
      service.loadMine();
      http.expectOne('/api/people/mine').flush('down', { status: 500, statusText: 'Server Error' });
      expect(service.mineState()).toBe('error');
    });

    it('marks a payee, then reads the list and the payees again', () => {
      service.markMine(7).subscribe();
      const req = http.expectOne({ method: 'POST', url: '/api/people/mine' });
      expect(req.request.body).toEqual({ payee_id: 7 });
      req.flush({ save_id: 3 });
      http.expectOne('/api/people/mine').flush({ items: [mine()] });
      http.expectOne('/api/parties').flush({ items: [] });
      expect(service.mine().length).toBe(1);
    });

    it('does not read anything again when the mark is refused', () => {
      service.markMine(7).subscribe({ error: () => undefined });
      http.expectOne('/api/people/mine').flush({}, { status: 409, statusText: 'Conflict' });
      http.expectNone('/api/parties');
    });
  });
});
