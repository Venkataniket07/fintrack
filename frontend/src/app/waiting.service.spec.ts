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
});
