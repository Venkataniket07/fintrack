import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { link, missedPage, missedPair, ownPayee, transferPage } from './testing/transfer-fixture';
import { TransfersService } from './transfers.service';
import { WaitingService } from './waiting.service';

describe('TransfersService', () => {
  let http: HttpTestingController;
  let service: TransfersService;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    http = TestBed.inject(HttpTestingController);
    service = TestBed.inject(TransfersService);
  });

  afterEach(() => http.verify());

  describe('load', () => {
    it('asks for one status, one page, from the relative API url', () => {
      service.load('confirmed', 50);
      expect(service.state()).toBe('loading');
      http
        .expectOne('/api/transfers?status=confirmed&limit=50&offset=50')
        .flush(transferPage([link({ status: 'confirmed' })], { total: 120, offset: 50 }));
      expect(service.state()).toBe('ready');
      expect(service.items().map((l) => l.id)).toEqual([1]);
      expect([service.total(), service.offset()]).toEqual([120, 50]);
      expect(service.counts().confirmed).toBe(1);
    });

    it('keeps the list on screen during a quiet reload and when it fails', () => {
      service.load('suggested');
      http.expectOne('/api/transfers?status=suggested&limit=50&offset=0').flush(transferPage([link()]));
      service.load('suggested', 0, true);
      expect(service.state()).toBe('ready');
      http
        .expectOne('/api/transfers?status=suggested&limit=50&offset=0')
        .flush('down', { status: 500, statusText: 'Server Error' });
      expect(service.state()).toBe('ready');
      expect(service.items().length).toBe(1);
    });

    it('reports an error when a normal load fails', () => {
      service.load('suggested');
      http.expectOne('/api/transfers?status=suggested&limit=50&offset=0').flush('down', { status: 500, statusText: 'Server Error' });
      expect(service.state()).toBe('error');
    });

    it('lets a newer load replace an older one still in flight', () => {
      service.load('suggested');
      const first = http.expectOne('/api/transfers?status=suggested&limit=50&offset=0');
      service.load('rejected');
      expect(first.cancelled).toBe(true);
      http.expectOne('/api/transfers?status=rejected&limit=50&offset=0').flush(transferPage([]));
      expect(service.items()).toEqual([]);
    });
  });

  describe('the calls the user makes', () => {
    it('match posts with no body and returns the counts', () => {
      let got = { suggested: -1, sweeps: -1, cash: -1 };
      service.match().subscribe((r) => (got = r));
      const req = http.expectOne('/api/transfers/match');
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toBeNull();
      req.flush({ suggested: 2, sweeps: 1, cash: 3 });
      expect(got).toEqual({ suggested: 2, sweeps: 1, cash: 3 });
    });

    it.each([
      ['confirm', 'confirm'],
      ['reject', 'reject'],
      ['restore', 'restore'],
    ] as const)('%s posts to its own url', (method, path) => {
      service[method](7).subscribe();
      const req = http.expectOne(`/api/transfers/7/${path}`);
      expect(req.request.method).toBe('POST');
      req.flush(link({ id: 7 }));
    });

    it.each([
      ['confirm', '/api/transfers/7/confirm'],
      ['reject', '/api/transfers/7/reject'],
      ['restore', '/api/transfers/7/restore'],
    ] as const)('%s asks the sidebar to count again', (method, url) => {
      TestBed.inject(WaitingService).start();
      service[method](7).subscribe();
      http.expectOne(url).flush(link({ id: 7 }));
      http.expectOne('/api/waiting').flush({ recurring: 0, transfers: 0, people: 0 });
    });

    it('match, unlink and a manual link also ask the sidebar to count again', () => {
      TestBed.inject(WaitingService).start();
      service.match().subscribe();
      http.expectOne('/api/transfers/match').flush({ suggested: 0, sweeps: 0, cash: 0 });
      http.expectOne('/api/waiting').flush({ recurring: 0, transfers: 0, people: 0 });
      service.unlink(7).subscribe();
      http.expectOne('/api/transfers/7/unlink').flush({ link: null });
      http.expectOne('/api/waiting').flush({ recurring: 0, transfers: 0, people: 0 });
      service.linkManually({ transaction_id: 5, account_id: 9 }).subscribe();
      http.expectOne('/api/transfers').flush(link({ status: 'confirmed', source: 'manual' }));
      http.expectOne('/api/waiting').flush({ recurring: 0, transfers: 0, people: 0 });
    });

    it('unlink returns the suggestion it went back to, or null when the link was removed', () => {
      const seen: (number | null)[] = [];
      service.unlink(7).subscribe((r) => seen.push(r.link?.id ?? null));
      http.expectOne('/api/transfers/7/unlink').flush({ link: link({ id: 7 }) });
      service.unlink(8).subscribe((r) => seen.push(r.link?.id ?? null));
      http.expectOne('/api/transfers/8/unlink').flush({ link: null });
      expect(seen).toEqual([7, null]);
    });

    it('a manual link sends the row and either the other row or the account', () => {
      service.linkManually({ transaction_id: 5, account_id: 9 }).subscribe();
      const req = http.expectOne('/api/transfers');
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual({ transaction_id: 5, account_id: 9 });
      req.flush(link({ status: 'confirmed', source: 'manual' }));
    });
  });

  describe('possible misses', () => {
    const LIST = '/api/transfers/possible-misses';

    it('loads the pairs from their own url and leaves the links alone', () => {
      service.loadMisses();
      expect(service.missesState()).toBe('loading');
      http.expectOne(LIST).flush(missedPage([missedPair()], { answered: 3 }));
      expect(service.missesState()).toBe('ready');
      expect([service.misses().items.length, service.misses().answered]).toEqual([1, 3]);
      expect(service.items()).toEqual([]);
    });

    it('keeps the pairs on screen during a quiet reload and when it fails', () => {
      service.loadMisses();
      http.expectOne(LIST).flush(missedPage([missedPair()]));
      service.loadMisses(true);
      expect(service.missesState()).toBe('ready');
      http.expectOne(LIST).flush('down', { status: 500, statusText: 'Server Error' });
      expect(service.missesState()).toBe('ready');
      expect(service.misses().items.length).toBe(1);
    });

    it('reports an error when a normal load fails', () => {
      service.loadMisses();
      http.expectOne(LIST).flush('down', { status: 500, statusText: 'Server Error' });
      expect(service.missesState()).toBe('error');
    });

    it('an answer posts the two row ids and the answer', () => {
      service.answerMiss({ debit_transaction_id: 4, credit_transaction_id: 5, answer: 'no' }).subscribe();
      const req = http.expectOne(`${LIST}/answer`);
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual({ debit_transaction_id: 4, credit_transaction_id: 5, answer: 'no' });
      req.flush({ link: null, answered: 1 });
    });

    it('takes a No back by posting the same two row ids', () => {
      let answered = -1;
      service.undoMiss({ debit_transaction_id: 4, credit_transaction_id: 5 }).subscribe((r) => (answered = r.answered));
      const req = http.expectOne(`${LIST}/answer/undo`);
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual({ debit_transaction_id: 4, credit_transaction_id: 5 });
      req.flush({ answered: 0 });
      expect(answered).toBe(0);
    });
  });

  describe('own payees', () => {
    const LIST = '/api/transfers/own-payees';

    it('loads the payees to ask about', () => {
      service.loadOwnPayees();
      expect(service.ownPayeeState()).toBe('loading');
      http.expectOne(LIST).flush({ items: [ownPayee()] });
      expect(service.ownPayeeState()).toBe('ready');
      expect(service.ownPayees().map((o) => o.payee_name)).toEqual(['Test User']);
    });

    it('reports an error when a normal load fails, and keeps the list during a quiet one', () => {
      service.loadOwnPayees();
      http.expectOne(LIST).flush('down', { status: 500, statusText: 'Server Error' });
      expect(service.ownPayeeState()).toBe('error');
      service.loadOwnPayees();
      http.expectOne(LIST).flush({ items: [ownPayee()] });
      service.loadOwnPayees(true);
      http.expectOne(LIST).flush('down', { status: 500, statusText: 'Server Error' });
      expect(service.ownPayeeState()).toBe('ready');
      expect(service.ownPayees().length).toBe(1);
    });

    it('an answer posts the payee and the answer, and takes only that payee off the list once it is saved', () => {
      service.loadOwnPayees();
      http.expectOne(LIST).flush({ items: [ownPayee(), ownPayee({ payee_id: 8, payee_name: 'Test Wallet' })] });
      service.answerOwnPayee(7, 'yes').subscribe();
      const req = http.expectOne(`${LIST}/answer`);
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual({ payee_id: 7, answer: 'yes' });
      expect(service.ownPayees().length).toBe(2);
      req.flush({ save_id: 4 });
      expect(service.ownPayees().map((o) => o.payee_id)).toEqual([8]);
    });

    it('takes a No back by posting the UPI IDs it was kept for', () => {
      let restored = -1;
      service.undoOwnPayeeNo([3, 4]).subscribe((r) => (restored = r.restored));
      const req = http.expectOne(`${LIST}/answer/undo`);
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual({ alias_ids: [3, 4] });
      req.flush({ restored: 2 });
      expect(restored).toBe(2);
    });

    it('leaves the list alone when the answer is refused', () => {
      service.loadOwnPayees();
      http.expectOne(LIST).flush({ items: [ownPayee()] });
      service.answerOwnPayee(7, 'no').subscribe({ error: () => undefined });
      http.expectOne(`${LIST}/answer`).flush({}, { status: 409, statusText: 'Conflict' });
      expect(service.ownPayees().length).toBe(1);
    });
  });
});
