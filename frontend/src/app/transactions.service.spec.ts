import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { TransactionFilter } from './models/transaction';
import { page, similarRows, txn } from './testing/transaction-fixture';
import { ListPrefs, NO_FILTER, TransactionsService, UNCATEGORISED, filterParams } from './transactions.service';

describe('TransactionsService', () => {
  let http: HttpTestingController;
  let service: TransactionsService;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    http = TestBed.inject(HttpTestingController);
    service = TestBed.inject(TransactionsService);
  });

  afterEach(() => http.verify());

  const query = (f: Partial<TransactionFilter>, offset = 0) =>
    filterParams({ ...NO_FILTER, ...f }, offset).toString();

  describe('counting', () => {
    it('asks for one row and reads how many match, changing nothing on screen', () => {
      let got = -1;
      service.count({ ...NO_FILTER, kind: 'review', date_from: '2026-10-01', date_to: '2026-10-27' }).subscribe((n) => (got = n));
      http
        .expectOne('/api/transactions?limit=1&offset=0&date_from=2026-10-01&date_to=2026-10-27&kind=review')
        .flush(page([txn()], { total: 12, limit: 1 }));
      expect(got).toBe(12);
      expect(service.items()).toEqual([]);
    });
  });

  describe('the query string', () => {
    it('sends only the page when nothing is filtered', () => {
      expect(query({})).toBe('limit=50&offset=0');
    });

    it('sends each filter that is set', () => {
      expect(
        query({ account_id: 3, date_from: '2026-01-01', date_to: '2026-01-31', category: 'food', flagged: true }, 100),
      ).toBe('limit=50&offset=100&account_id=3&date_from=2026-01-01&date_to=2026-01-31&category=food&flagged=true');
    });

    it('asks for uncategorised rows with its own parameter, not as a category', () => {
      expect(query({ category: UNCATEGORISED })).toBe('limit=50&offset=0&uncategorised=true');
    });

    it('sends the words to search for, trimmed, and nothing when they are blank', () => {
      expect(query({ q: '  chai  chaat ' })).toBe('limit=50&offset=0&q=chai%20chaat');
      expect(query({ q: '   ' })).toBe('limit=50&offset=0');
      expect(query({ q: '' })).toBe('limit=50&offset=0');
    });

    it('sends the payee of a row when asked for one', () => {
      expect(query({ party_id: 7 })).toBe('limit=50&offset=0&party_id=7');
    });

    it('sends the page size it is given', () => {
      expect(filterParams(NO_FILTER, 75, 25).toString()).toBe('limit=25&offset=75');
    });

    it('sends the transfer filter when it is set, and nothing when it is not', () => {
      expect(query({ transfer: 'confirmed' })).toBe('limit=50&offset=0&transfer=confirmed');
      expect(query({ transfer: 'none' })).toBe('limit=50&offset=0&transfer=none');
      expect(query({ transfer: '' })).toBe('limit=50&offset=0');
    });

    it('sends the direction and the not-confirmed transfer filter that a report line needs', () => {
      expect(query({ direction: 'debit', transfer: 'not_confirmed' })).toBe(
        'limit=50&offset=0&transfer=not_confirmed&direction=debit',
      );
      expect(query({ direction: 'credit' })).toBe('limit=50&offset=0&direction=credit');
      expect(query({ direction: '' })).not.toContain('direction');
    });

    it('sends the kind of row, and nothing for all', () => {
      expect(query({ kind: 'review' })).toBe('limit=50&offset=0&kind=review');
      expect(query({ kind: 'invest', direction: 'debit' })).toBe('limit=50&offset=0&direction=debit&kind=invest');
      expect(query({ kind: '' })).not.toContain('kind');
    });

    it('does not send a flagged filter that is off', () => {
      expect(query({ flagged: false })).not.toContain('flagged');
    });
  });

  describe('load', () => {
    it('fills the list and the total from the relative API url', () => {
      service.load(NO_FILTER);
      expect(service.state()).toBe('loading');
      http.expectOne('/api/transactions?limit=50&offset=0').flush(page([txn()], { total: 120 }));
      expect(service.state()).toBe('ready');
      expect(service.items().map((t) => t.id)).toEqual([1]);
      expect(service.total()).toBe(120);
      expect(service.offset()).toBe(0);
    });

    it('pages 50 rows at a time until told otherwise, then by the chosen size', () => {
      expect(service.pageSize()).toBe(50);
      service.pageSize.set(100);
      service.load(NO_FILTER);
      http.expectOne('/api/transactions?limit=100&offset=0').flush(page([txn()], { limit: 100 }));
    });

    it('asks for the page at the offset', () => {
      service.load(NO_FILTER, 50);
      http.expectOne('/api/transactions?limit=50&offset=50').flush(page([txn()], { total: 60, offset: 50 }));
      expect(service.offset()).toBe(50);
    });

    it('reports a failed load without the API reason, and recovers on retry', () => {
      service.load(NO_FILTER);
      http.expectOne('/api/transactions?limit=50&offset=0').flush('down', { status: 500, statusText: 'Server Error' });
      expect(service.state()).toBe('error');
      expect(service.problem()).toBe('');
      service.load(NO_FILTER);
      http.expectOne('/api/transactions?limit=50&offset=0').flush(page([txn()]));
      expect(service.state()).toBe('ready');
    });

    it('keeps the API reason for a backwards date range', () => {
      service.load({ ...NO_FILTER, date_from: '2026-02-01', date_to: '2026-01-01' });
      http
        .expectOne((r) => r.url === '/api/transactions')
        .flush(
          { detail: { code: 'bad_range', message: 'The start date is after the end date.' } },
          { status: 400, statusText: 'Bad Request' },
        );
      expect(service.state()).toBe('error');
      expect(service.problem()).toBe('The start date is after the end date.');
    });

    it('keeps what is on screen during a quiet reload, and when a quiet reload fails', () => {
      service.load(NO_FILTER);
      http.expectOne('/api/transactions?limit=50&offset=0').flush(page([txn()]));
      service.load(NO_FILTER, 0, true);
      expect(service.state()).toBe('ready');
      http.expectOne('/api/transactions?limit=50&offset=0').flush('down', { status: 500, statusText: 'Server Error' });
      expect(service.state()).toBe('ready');
      expect(service.items().length).toBe(1);
    });

    it('ignores an older answer that arrives after a newer request was made', () => {
      service.load(NO_FILTER);
      const old = http.expectOne('/api/transactions?limit=50&offset=0');
      service.load({ ...NO_FILTER, category: 'food' });
      expect(old.cancelled).toBe(true);
      http.expectOne('/api/transactions?limit=50&offset=0&category=food').flush(page([txn({ id: 2 })]));
      expect(service.items().map((t) => t.id)).toEqual([2]);
    });
  });

  it('puts a saved row in place without reloading', () => {
    service.load(NO_FILTER);
    http.expectOne('/api/transactions?limit=50&offset=0').flush(page([txn({ id: 1 }), txn({ id: 2 })]));
    service.replace(txn({ id: 2, category_key: 'food', category_source: 'manual' }));
    expect(service.items().map((t) => t.category_source)).toEqual(['none', 'manual']);
  });

  it('marks a row as in a transfer, and clears the mark, without reloading', () => {
    service.load(NO_FILTER);
    http.expectOne('/api/transactions?limit=50&offset=0').flush(page([txn({ id: 1 }), txn({ id: 2 })]));
    service.setTransfer(2, 9, 'confirmed');
    expect(service.items().map((t) => [t.transfer_link_id, t.transfer_status])).toEqual([
      [null, null],
      [9, 'confirmed'],
    ]);
    service.setTransfer(2, null, null);
    expect(service.items().map((t) => t.transfer_status)).toEqual([null, null]);
  });

  it('patches a category and gets the row back', () => {
    let got = txn();
    service.setCategory(7, 'food').subscribe((t) => (got = t));
    const req = http.expectOne('/api/transactions/7');
    expect(req.request.method).toBe('PATCH');
    expect(req.request.body).toEqual({ category_key: 'food' });
    req.flush(txn({ id: 7, category_key: 'food', category_source: 'manual' }));
    expect(got.category_source).toBe('manual');
  });

  it('asks for the rows a link by hand could pair a row with', () => {
    let got: { count: number; items: { id: number }[] } = { count: 0, items: [] };
    service.linkCandidates(7).subscribe((c) => (got = c));
    const req = http.expectOne('/api/transactions/7/link-candidates');
    expect(req.request.method).toBe('GET');
    req.flush({ count: 2, items: [txn({ id: 8 }), txn({ id: 9 })] });
    expect(got.count).toBe(2);
    expect(got.items.map((t) => t.id)).toEqual([8, 9]);
  });

  it('asks for the similar rows of one row', () => {
    service.similar(7).subscribe();
    const req = http.expectOne('/api/transactions/7/similar');
    expect(req.request.method).toBe('GET');
    req.flush(similarRows([txn({ id: 8 })]));
  });

  it('patches a note, and null clears it', () => {
    service.setNote(7, 'Test note text').subscribe();
    const set = http.expectOne('/api/transactions/7');
    expect(set.request.method).toBe('PATCH');
    expect(set.request.body).toEqual({ note: 'Test note text' });
    set.flush(txn({ id: 7, note: 'Test note text' }));
    service.setNote(7, null).subscribe();
    const clear = http.expectOne('/api/transactions/7');
    expect(clear.request.body).toEqual({ note: null });
    clear.flush(txn({ id: 7 }));
  });

  it('patches a person, and null clears it, sending nothing else', () => {
    let got = txn();
    service.setPerson(7, 3).subscribe((t) => (got = t));
    const set = http.expectOne('/api/transactions/7');
    expect(set.request.method).toBe('PATCH');
    expect(set.request.body).toEqual({ person_id: 3 });
    set.flush(txn({ id: 7, person_id: 3, person_name: 'Test Person One' }));
    expect(got.person_name).toBe('Test Person One');
    service.setPerson(7, null).subscribe();
    const clear = http.expectOne('/api/transactions/7');
    expect(clear.request.body).toEqual({ person_id: null });
    clear.flush(txn({ id: 7 }));
  });

  it('asks for the similar rows of a person with the for parameter', () => {
    service.similar(7, 'person').subscribe();
    const req = http.expectOne('/api/transactions/7/similar?for=person');
    expect(req.request.method).toBe('GET');
    req.flush(similarRows([txn({ id: 8 })]));
  });

  it('applies a person to exactly the confirmed ids, as a person and not a category', () => {
    let changed = 0;
    service.applySimilarPerson(7, 3, [8, 9]).subscribe((r) => (changed = r.changed));
    const req = http.expectOne('/api/transactions/7/similar/apply');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ person_id: 3, transaction_ids: [8, 9] });
    req.flush({ changed: 2 });
    expect(changed).toBe(2);
  });

  describe('pages', () => {
    it('counts the pages from the total and the page size, at least one', () => {
      expect(service.pageCount()).toBe(1);
      service.load(NO_FILTER);
      http.expectOne('/api/transactions?limit=50&offset=0').flush(page([txn()], { total: 120 }));
      expect(service.pageCount()).toBe(3);
      expect(service.pageNumber()).toBe(1);
      service.load(NO_FILTER, 100);
      http.expectOne('/api/transactions?limit=50&offset=100').flush(page([txn()], { total: 120, offset: 100 }));
      expect(service.pageNumber()).toBe(3);
    });

    it('has exactly as many pages as full pages when the total divides evenly', () => {
      service.load(NO_FILTER);
      http.expectOne('/api/transactions?limit=50&offset=0').flush(page([txn()], { total: 100 }));
      expect(service.pageCount()).toBe(2);
    });

    it('has one page for no rows', () => {
      service.load(NO_FILTER);
      http.expectOne('/api/transactions?limit=50&offset=0').flush(page([], { total: 0 }));
      expect(service.pageCount()).toBe(1);
    });

    it('keeps the page size the user chose across lists', () => {
      service.pageSize.set(25);
      expect(TestBed.inject(ListPrefs).pageSize()).toBe(25);
    });
  });

  it('applies a category to exactly the confirmed ids', () => {
    let changed = 0;
    service.applySimilar(7, 'food', [8, 9]).subscribe((r) => (changed = r.changed));
    const req = http.expectOne('/api/transactions/7/similar/apply');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ category_key: 'food', transaction_ids: [8, 9] });
    req.flush({ changed: 2 });
    expect(changed).toBe(2);
  });
});
