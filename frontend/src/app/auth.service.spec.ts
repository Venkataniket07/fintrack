import { HttpErrorResponse, HttpHeaders, provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { AuthService, authFailure, safeNext } from './auth.service';
import { SessionClock } from './session-clock';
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
    auth.setup('first password', 'TEST-CODE').subscribe();
    const setup = http.expectOne('/api/auth/setup');
    expect(setup.request.body).toEqual({ password: 'first password', code: 'TEST-CODE' });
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
    auth.setup('first password', 'TEST-CODE').subscribe();
    http.expectOne('/api/auth/setup').flush({ password_set: true, logged_in: true });
    auth.logout().subscribe();
    http.expectOne('/api/auth/logout').flush(null, { status: 204, statusText: 'No Content' });
    expect(channel.sent).toEqual(['login', 'login', 'logout']);
  });

  it('sends the current and the new password in the body of a change, and stays logged in', () => {
    auth.status.set({ password_set: true, logged_in: true });
    let done = false;
    auth.changePassword('old one here', 'new one here').subscribe(() => (done = true));
    const req = http.expectOne('/api/auth/password');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ current: 'old one here', new: 'new one here' });
    req.flush(null, { status: 204, statusText: 'No Content' });
    expect(done).toBe(true);
    expect(auth.loggedIn()).toBe(true);
    expect(channel.sent).toEqual([]);
  });

  it('sets a new password with a recovery code and starts no session', () => {
    let done = false;
    auth.useRecoveryCode('ABCDE-FGHJK-LMNPQ-RSTUV-WXYZ2', 'new one here').subscribe(() => (done = true));
    const req = http.expectOne('/api/auth/recovery/use');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ code: 'ABCDE-FGHJK-LMNPQ-RSTUV-WXYZ2', new: 'new one here' });
    req.flush(null, { status: 204, statusText: 'No Content' });
    expect(done).toBe(true);
    expect(auth.loggedIn()).toBe(false);
    expect(channel.sent).toEqual([]);
  });

  it('stays logged in after a wrong current password', () => {
    auth.status.set({ password_set: true, logged_in: true });
    auth.changePassword('nope', 'new one here').subscribe({ error: () => undefined });
    http
      .expectOne('/api/auth/password')
      .flush({ detail: 'Wrong password.' }, { status: 403, statusText: 'Forbidden' });
    expect(auth.loggedIn()).toBe(true);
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

describe('AuthService session clock', () => {
  let http: HttpTestingController;
  let auth: AuthService;
  let clock: SessionClock;
  let channel: FakeSessionChannel;
  const live = {
    password_set: true,
    logged_in: true,
    idle_seconds_left: 1800,
    session_seconds_left: 43200,
    idle_limit_seconds: 1800,
  };

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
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
    clock = TestBed.inject(SessionClock);
  });

  afterEach(() => {
    http.verify();
    vi.useRealTimers();
  });

  it('takes the times from a login, a setup and a status', () => {
    auth.login('first password').subscribe();
    http.expectOne('/api/auth/login').flush(live);
    expect(clock.idleSecondsLeft()).toBe(1800);
    clock.clear();
    auth.setup('first password', 'TEST-CODE').subscribe();
    http.expectOne('/api/auth/setup').flush(live);
    expect(clock.sessionSecondsLeft()).toBe(43200);
    clock.clear();
    auth.refresh().subscribe();
    http.expectOne('/api/auth/status').flush({ ...live, idle_seconds_left: 900 });
    expect(clock.idleSecondsLeft()).toBe(900);
  });

  it('forgets the times when the session ends, by logout or by the server', () => {
    auth.status.set(live);
    clock.learn(live);
    auth.expire();
    expect(clock.idleSecondsLeft()).toBeNull();
    auth.login('first password').subscribe();
    http.expectOne('/api/auth/login').flush(live);
    auth.logout().subscribe();
    http.expectOne('/api/auth/logout').flush(null, { status: 204, statusText: 'No Content' });
    expect(clock.idleSecondsLeft()).toBeNull();
  });

  it('starts the idle time over after a request, and tells the other tabs at most twice a minute', () => {
    auth.status.set(live);
    clock.learn(live);
    vi.setSystemTime(Date.now() + 600_000);
    auth.active();
    expect(clock.idleSecondsLeft()).toBeGreaterThan(1700);
    vi.setSystemTime(Date.now() + 10_000);
    auth.active();
    vi.setSystemTime(Date.now() + 25_000);
    auth.active();
    expect(channel.sent).toEqual(['active', 'active']);
  });

  it('counts a request only while there is a session', () => {
    auth.active();
    expect(channel.sent).toEqual([]);
    expect(clock.idleSecondsLeft()).toBeNull();
  });

  it('starts the idle time over when another tab reports a request', () => {
    auth.status.set(live);
    clock.learn(live);
    vi.setSystemTime(Date.now() + 900_000);
    auth.heardActive();
    expect(clock.idleSecondsLeft()).toBeGreaterThan(1700);
    expect(channel.sent).toEqual([]); // passing the news on would bounce it between tabs for ever
  });

  it('does not let another tab start a clock for a tab that is logged out', () => {
    auth.heardActive();
    expect(clock.idleSecondsLeft()).toBeNull();
  });

  it('never asks the server just because time passes', () => {
    auth.status.set(live);
    clock.learn(live);
    vi.setSystemTime(Date.now() + 43_200_000);
    expect(clock.idleSecondsLeft()).toBe(0);
    http.expectNone(() => true);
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
