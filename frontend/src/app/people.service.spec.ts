import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { PeopleService } from './people.service';
import { person } from './testing/transaction-fixture';

describe('PeopleService', () => {
  let http: HttpTestingController;
  let service: PeopleService;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    http = TestBed.inject(HttpTestingController);
    service = TestBed.inject(PeopleService);
  });

  afterEach(() => http.verify());

  it('loads the people from the relative API url', () => {
    service.load();
    expect(service.state()).toBe('loading');
    http.expectOne('/api/people').flush({ items: [person({ id: 1, name: 'Test Person One', count: 3 })] });
    expect(service.state()).toBe('ready');
    expect(service.people().map((p) => [p.name, p.count])).toEqual([['Test Person One', 3]]);
  });

  it('reports a failed load, and recovers on retry', () => {
    service.load();
    http.expectOne('/api/people').flush('down', { status: 500, statusText: 'Server Error' });
    expect(service.state()).toBe('error');
    service.load();
    http.expectOne('/api/people').flush({ items: [] });
    expect(service.state()).toBe('ready');
  });

  it('adds a person by name and keeps the list in name order', () => {
    service.people.set([person({ id: 1, name: 'Test Person One' }), person({ id: 2, name: 'Test Person Two' })]);
    let added = person();
    service.add('Test Person Three').subscribe((p) => (added = p));
    const req = http.expectOne('/api/people');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ name: 'Test Person Three' });
    req.flush(person({ id: 3, name: 'Test Person Three' }), { status: 201, statusText: 'Created' });
    expect(added.id).toBe(3);
    expect(service.people().map((p) => p.name)).toEqual(['Test Person One', 'Test Person Three', 'Test Person Two']);
  });

  it('does not list a person twice when the name already exists', () => {
    service.people.set([person({ id: 1, name: 'Test Person One' })]);
    service.add('test person one').subscribe();
    http.expectOne('/api/people').flush(person({ id: 1, name: 'Test Person One' }));
    expect(service.people().length).toBe(1);
  });

  it('leaves the list alone when a name is refused', () => {
    service.people.set([person({ id: 1 })]);
    let failed = false;
    service.add('   ').subscribe({ error: () => (failed = true) });
    http
      .expectOne('/api/people')
      .flush({ detail: { code: 'bad_name', message: 'Bad name.' } }, { status: 400, statusText: 'Bad Request' });
    expect(failed).toBe(true);
    expect(service.people().length).toBe(1);
  });

  it('asks which people a row’s name fits, and changes nothing', () => {
    let got: unknown;
    service.fitsFor(7).subscribe((f) => (got = f));
    const req = http.expectOne('/api/people/row-suggestions/7');
    expect(req.request.method).toBe('GET');
    const one = {
      person_id: 1,
      name: 'Test Person One',
      matched: 'name',
      score: 50,
      reasons: [{ points: 50, text: "The name on this row is Test Person One's name." }],
    };
    req.flush({ items: [one] });
    expect(got).toEqual([one]);
    expect(service.people()).toEqual([]);
  });
});
