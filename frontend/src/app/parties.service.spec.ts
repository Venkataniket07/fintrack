import { HttpErrorResponse, provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { PartiesService, partyReason } from './parties.service';
import { PeopleService } from './people.service';
import { party } from './testing/party-fixture';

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
    expect(service.notice()).toBe('Renamed to Alpha Shop.');
  });

  it('merges: the source goes, the target is replaced by its new totals', () => {
    service.parties.set(two());
    service.merge(1, 2).subscribe();
    const req = http.expectOne('/api/parties/1/merge');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ into: 2 });
    req.flush({ ...two()[1], count: 3, debit_paise: 350, aliases: 3 });
    expect(service.parties().map((p) => [p.id, p.count, p.debit_paise, p.credit_paise])).toEqual([[2, 3, 350, 70]]);
    expect(service.notice()).toBe('Merged Test Shop into Test Person.');
  });

  it('leaves the list and the notice alone when a change is refused', () => {
    service.parties.set(two());
    let reason = '';
    service.rename(1, ' ').subscribe({ error: (e: HttpErrorResponse) => (reason = partyReason(e)) });
    http
      .expectOne('/api/parties/1')
      .flush({ detail: { code: 'bad_name', message: 'Type a name.' } }, { status: 400, statusText: 'Bad Request' });
    expect(reason).toBe('Type a name.');
    expect(service.parties()).toEqual(two());
    expect(service.notice()).toBe('');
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
});
