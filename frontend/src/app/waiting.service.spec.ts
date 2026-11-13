import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { WaitingService } from './waiting.service';

describe('WaitingService', () => {
  let http: HttpTestingController;
  let waiting: WaitingService;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    waiting = TestBed.inject(WaitingService);
  });

  afterEach(() => http.verify());

  it('starts with nothing waiting', () => {
    expect(waiting.counts()).toEqual({ recurring: 0, transfers: 0, people: 0 });
  });

  it('asks for nothing until the shell has started it', () => {
    waiting.load();
    http.expectNone('/api/waiting');
  });

  it('reads the counts once started', () => {
    waiting.start();
    waiting.load();
    http.expectOne('/api/waiting').flush({ recurring: 2, transfers: 5, people: 4 });
    expect(waiting.counts()).toEqual({ recurring: 2, transfers: 5, people: 4 });
  });

  it('keeps the last counts when a read fails', () => {
    waiting.start();
    waiting.load();
    http.expectOne('/api/waiting').flush({ recurring: 2, transfers: 5, people: 4 });
    waiting.load();
    http.expectOne('/api/waiting').flush('down', { status: 500, statusText: 'Server Error' });
    expect(waiting.counts()).toEqual({ recurring: 2, transfers: 5, people: 4 });
  });

  it('forgets the counts and stops asking when the shell stops it (logged out)', () => {
    waiting.start();
    waiting.load();
    http.expectOne('/api/waiting').flush({ recurring: 2, transfers: 5, people: 4 });
    waiting.stop();
    expect(waiting.counts()).toEqual({ recurring: 0, transfers: 0, people: 0 });
    waiting.load();
    http.expectNone('/api/waiting');
  });

  it('asks again once, not once per call, when a read is already out', () => {
    waiting.start();
    waiting.load();
    waiting.load();
    waiting.load();
    const first = http.expectOne('/api/waiting');
    http.expectNone('/api/waiting');
    first.flush({ recurring: 1, transfers: 1, people: 1 });
    http.expectOne('/api/waiting').flush({ recurring: 2, transfers: 2, people: 2 });
    http.expectNone('/api/waiting');
    expect(waiting.counts()).toEqual({ recurring: 2, transfers: 2, people: 2 });
  });

  it('takes the answer of the read that is out for a page load or a login, and does not ask again', () => {
    waiting.start();
    waiting.load(true);
    waiting.load(true);
    http.expectOne('/api/waiting').flush({ recurring: 1, transfers: 1, people: 1 });
    http.expectNone('/api/waiting');
    expect(waiting.counts()).toEqual({ recurring: 1, transfers: 1, people: 1 });
  });

  it('still asks again for a decision that comes while a page-load read is out', () => {
    waiting.start();
    waiting.load(true);
    waiting.load();
    http.expectOne('/api/waiting').flush({ recurring: 1, transfers: 1, people: 1 });
    http.expectOne('/api/waiting').flush({ recurring: 0, transfers: 1, people: 1 });
  });

  it('asks again after a failed read when a call came in meanwhile', () => {
    waiting.start();
    waiting.load();
    waiting.load();
    http.expectOne('/api/waiting').flush('down', { status: 500, statusText: 'Server Error' });
    http.expectOne('/api/waiting').flush({ recurring: 3, transfers: 3, people: 3 });
    expect(waiting.counts()).toEqual({ recurring: 3, transfers: 3, people: 3 });
  });

  it('does not ask again after a stop that came while a read was out', () => {
    waiting.start();
    waiting.load();
    waiting.load();
    const first = http.expectOne('/api/waiting');
    waiting.stop();
    first.flush({ recurring: 1, transfers: 1, people: 1 });
    http.expectNone('/api/waiting');
    expect(waiting.counts()).toEqual({ recurring: 0, transfers: 0, people: 0 });
  });
});
