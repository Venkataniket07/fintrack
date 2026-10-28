import { HttpErrorResponse, HttpHeaders, provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { AuthService, authFailure, safeNext } from './auth.service';
import { SESSION_CHANNEL } from './session-sync';
import { FakeSessionChannel } from './testing/session-channel';

describe('AuthService', () => {
  let http: HttpTestingController;
  let auth: AuthService;
  let channel: FakeSessionChannel;

  beforeEach(() => {
    channel = new FakeSessionChannel();
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: SESSION_CHANNEL, useValue: channel },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    auth = TestBed.inject(AuthService);
  });

  afterEach(() => http.verify());

  it('knows nothing until the API has answered', () => {
    expect(auth.status()).toBeNull();
    expect(auth.loggedIn()).toBe(false);
  });

  it('keeps the status the API reports', () => {
    auth.refresh().subscribe();
    http.expectOne('/api/auth/status').flush({ password_set: true, logged_in: true });
    expect(auth.loggedIn()).toBe(true);
  });

  it('sends the password in the body of setup and login, and is logged in after', () => {
    auth.setup('first password').subscribe();
    const setup = http.expectOne('/api/auth/setup');
    expect(setup.request.body).toEqual({ password: 'first password' });
    setup.flush({ password_set: true, logged_in: true });
    auth.expire();
    expect(auth.loggedIn()).toBe(false);

    auth.login('first password').subscribe();
    const login = http.expectOne('/api/auth/login');
    expect(login.request.method).toBe('POST');
    login.flush({ password_set: true, logged_in: true });
    expect(auth.loggedIn()).toBe(true);
  });

  it('stays logged out after a wrong password', () => {
    auth.login('nope').subscribe({ error: () => undefined });
    http
      .expectOne('/api/auth/login')
      .flush({ detail: 'Wrong password.' }, { status: 401, statusText: 'Unauthorized' });
    expect(auth.loggedIn()).toBe(false);
  });

  it('is logged out, with the password still set, after logout', () => {
    auth.logout().subscribe();
    http.expectOne('/api/auth/logout').flush(null, { status: 204, statusText: 'No Content' });
    expect(auth.status()).toEqual({ password_set: true, logged_in: false });
  });

  it('tells the other tabs after a login, a setup and a logout', () => {
    auth.login('first password').subscribe();
    http.expectOne('/api/auth/login').flush({ password_set: true, logged_in: true });
    auth.setup('first password').subscribe();
    http.expectOne('/api/auth/setup').flush({ password_set: true, logged_in: true });
    auth.logout().subscribe();
    http.expectOne('/api/auth/logout').flush(null, { status: 204, statusText: 'No Content' });
    expect(channel.sent).toEqual(['login', 'login', 'logout']);
  });

  it('tells no one when a login fails or a logout could not be made', () => {
    auth.login('nope').subscribe({ error: () => undefined });
    http
      .expectOne('/api/auth/login')
      .flush({ detail: 'Wrong password.' }, { status: 401, statusText: 'Unauthorized' });
    auth.logout().subscribe({ error: () => undefined });
    http.expectOne('/api/auth/logout').flush('down', { status: 500, statusText: 'Server Error' });
    expect(channel.sent).toEqual([]);
  });
});

describe('authFailure', () => {
  const failure = (status: number, body: unknown, headers?: Record<string, string>) =>
    new HttpErrorResponse({ status, error: body, headers: new HttpHeaders(headers) });

  it('uses the API wording and the Retry-After seconds', () => {
    const e = failure(429, { detail: 'Too many attempts. Try again in 30 seconds.' }, { 'Retry-After': '30' });
    expect(authFailure(e, 'x')).toEqual({
      message: 'Too many attempts. Try again in 30 seconds.',
      wait: 30,
    });
  });

  it('has no wait without the header', () => {
    expect(authFailure(failure(401, { detail: 'Wrong password.' }), 'x')).toEqual({
      message: 'Wrong password.',
      wait: 0,
    });
  });

  it('falls back when the body has no message, and says so when the API is unreachable', () => {
    expect(authFailure(failure(500, null), 'Could not log in.').message).toBe('Could not log in.');
    expect(authFailure(failure(0, null), 'x').message).toContain('Could not reach the local API');
  });
});

describe('safeNext', () => {
  it.each([
    ['/accounts', '/accounts'],
    ['/transactions?month=2026-09', '/transactions?month=2026-09'],
    [null, '/'],
    ['', '/'],
    ['accounts', '/'],
    ['//example.com', '/'],
    ['https://example.com', '/'],
    ['/\\example.com', '/'],
  ])('%s -> %s', (given, expected) => {
    expect(safeNext(given)).toBe(expected);
  });
});
