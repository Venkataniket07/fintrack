import { Dialog } from '@angular/cdk/dialog';
import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { authInterceptor } from './auth.interceptor';
import { AuthService } from './auth.service';
import { SessionClock } from './session-clock';
import { SESSION_CHANNEL } from './session-sync';
import { FakeSessionChannel } from './testing/session-channel';

@Component({ template: '' })
class Blank {}

describe('authInterceptor', () => {
  let http: HttpTestingController;
  let client: HttpClient;
  let router: Router;
  let auth: AuthService;
  const settle = () => new Promise((resolve) => setTimeout(resolve));
  const unauthorized = { status: 401, statusText: 'Unauthorized' };

  beforeEach(async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([
          { path: 'accounts', component: Blank },
          { path: 'login', component: Blank },
          { path: 'setup', component: Blank },
        ]),
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
        { provide: SESSION_CHANNEL, useValue: new FakeSessionChannel() },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    client = TestBed.inject(HttpClient);
    router = TestBed.inject(Router);
    auth = TestBed.inject(AuthService);
    auth.status.set({ password_set: true, logged_in: true });
    await router.navigateByUrl('/accounts');
  });

  afterEach(() => {
    TestBed.inject(Dialog).closeAll();
    http.verify();
  });

  it('sends a 401 on a write to the login, with the page to come back to', async () => {
    let failed: number | null = null;
    client
      .post('/api/accounts', {})
      .subscribe({ error: (e: { status: number }) => (failed = e.status) });
    http.expectOne('/api/accounts').flush({ detail: 'Log in first.' }, unauthorized);
    await settle();
    expect(router.url).toBe('/login?next=%2Faccounts');
    expect(auth.loggedIn()).toBe(false);
    expect(failed).toBe(401); // the caller still sees the failure
  });

  it('leaves a 401 from /api/auth/* to the login form', async () => {
    client.post('/api/auth/login', { password: 'x' }).subscribe({ error: () => undefined });
    http.expectOne('/api/auth/login').flush({ detail: 'Wrong password.' }, unauthorized);
    await settle();
    expect(router.url).toBe('/accounts');
    expect(auth.loggedIn()).toBe(true);
  });

  it('ignores other failures', async () => {
    client.get('/api/accounts').subscribe({ error: () => undefined });
    http.expectOne('/api/accounts').flush('boom', { status: 500, statusText: 'Server Error' });
    await settle();
    expect(router.url).toBe('/accounts');
    expect(auth.loggedIn()).toBe(true);
  });

  it('counts a successful data request as activity, and nothing else', async () => {
    const active = vi.spyOn(auth, 'active');
    client.get('/api/accounts').subscribe();
    http.expectOne('/api/accounts').flush([]);
    expect(active).toHaveBeenCalledTimes(1);

    client.get('/api/auth/status').subscribe();
    http.expectOne('/api/auth/status').flush({ password_set: true, logged_in: true });
    client.get('/api/health').subscribe();
    http.expectOne('/api/health').flush({ status: 'ok' });
    client.get('/api/accounts').subscribe({ error: () => undefined });
    http.expectOne('/api/accounts').flush('boom', { status: 500, statusText: 'Server Error' });
    client.get('/api/accounts').subscribe({ error: () => undefined });
    http.expectOne('/api/accounts').flush({}, unauthorized);
    await settle();
    expect(active).toHaveBeenCalledTimes(1);
  });

  describe('a read that is refused', () => {
    const box = () => document.querySelector('app-relogin-dialog') as HTMLElement | null;
    const login = (password: string) => {
      const field = box()?.querySelector('input') as HTMLInputElement;
      field.value = password;
      (box()?.querySelector('button[type="submit"]') as HTMLButtonElement).click();
    };
    const lapse = () => {
      client.get('/api/accounts').subscribe({ error: () => undefined });
    };

    it('opens a login box over the page instead of leaving it', async () => {
      const got: unknown[] = [];
      client.get('/api/accounts').subscribe({ next: (v) => got.push(v), error: () => got.push('failed') });
      http.expectOne('/api/accounts').flush({}, unauthorized);
      TestBed.tick();
      await settle();
      expect(box()).not.toBeNull();
      expect(router.url).toBe('/accounts');
      expect(auth.loggedIn()).toBe(true); // the page keeps its layout while the box is up
      expect(got).toEqual([]); // the reader is still waiting, not failed
    });

    it('does not count the time left any more', () => {
      auth.status.set({
        password_set: true,
        logged_in: true,
        idle_seconds_left: 100,
        session_seconds_left: 5000,
        idle_limit_seconds: 1800,
      });
      TestBed.inject(SessionClock).learn(auth.status()!);
      lapse();
      http.expectOne('/api/accounts').flush({}, unauthorized);
      expect(TestBed.inject(SessionClock).idleSecondsLeft()).toBeNull();
    });

    it('asks again after a good login and gives the page what it asked for', async () => {
      const got: unknown[] = [];
      client.get('/api/accounts').subscribe((v) => got.push(v));
      http.expectOne('/api/accounts').flush({}, unauthorized);
      TestBed.tick();
      login('right one');
      http.expectOne('/api/auth/login').flush({ password_set: true, logged_in: true });
      await settle();
      http.expectOne('/api/accounts').flush([{ id: 1 }]);
      TestBed.tick();
      expect(got).toEqual([[{ id: 1 }]]);
      expect(box()).toBeNull();
      expect(router.url).toBe('/accounts');
    });

    it('stays up after a wrong password and does not ask again', async () => {
      lapse();
      http.expectOne('/api/accounts').flush({}, unauthorized);
      TestBed.tick();
      login('not it');
      http.expectOne('/api/auth/login').flush({ detail: 'Wrong password.' }, unauthorized);
      await settle();
      TestBed.tick();
      expect(box()?.textContent).toContain('Wrong password.');
      http.expectNone('/api/accounts');
    });

    it('is one box, and one login, for reads that fail together', async () => {
      const got: unknown[] = [];
      client.get('/api/accounts').subscribe((v) => got.push(['accounts', v]));
      client.get('/api/people').subscribe((v) => got.push(['people', v]));
      http.expectOne('/api/accounts').flush({}, unauthorized);
      http.expectOne('/api/people').flush({}, unauthorized);
      TestBed.tick();
      expect(document.querySelectorAll('app-relogin-dialog').length).toBe(1);
      login('right one');
      http.expectOne('/api/auth/login').flush({ password_set: true, logged_in: true });
      await settle();
      http.expectOne('/api/accounts').flush([]);
      http.expectOne('/api/people').flush([]);
      expect(got).toEqual([
        ['accounts', []],
        ['people', []],
      ]);
    });

    it('goes to the login page on request, and the reads fail as before', async () => {
      let failed: number | null = null;
      client.get('/api/accounts').subscribe({ error: (e: { status: number }) => (failed = e.status) });
      http.expectOne('/api/accounts').flush({}, unauthorized);
      TestBed.tick();
      (box()?.querySelector('button[type="button"]') as HTMLButtonElement).click();
      await settle();
      expect(router.url).toBe('/login?next=%2Faccounts');
      expect(auth.loggedIn()).toBe(false);
      expect(failed).toBe(401);
      expect(box()).toBeNull();
    });

    it('is not used on the login screen itself', async () => {
      await router.navigateByUrl('/login');
      lapse();
      http.expectOne('/api/accounts').flush({}, unauthorized);
      TestBed.tick();
      expect(box()).toBeNull();
      expect(auth.loggedIn()).toBe(false);
    });
  });

  it('does not redirect again when already on the login screen', async () => {
    await router.navigateByUrl('/login');
    client.get('/api/accounts').subscribe({ error: () => undefined });
    http.expectOne('/api/accounts').flush({}, unauthorized);
    await settle();
    expect(router.url).toBe('/login');
  });
});
