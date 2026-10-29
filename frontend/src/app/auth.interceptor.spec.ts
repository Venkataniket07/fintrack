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

  describe('a write that is refused', () => {
    const box = () => document.querySelector('app-relogin-dialog') as HTMLElement | null;
    const login = (password: string) => {
      const field = box()?.querySelector('input') as HTMLInputElement;
      field.value = password;
      (box()?.querySelector('button[type="submit"]') as HTMLButtonElement).click();
    };
    const writes = [
      ['POST', (c: HttpClient) => c.post('/api/accounts', {})],
      ['PATCH', (c: HttpClient) => c.patch('/api/accounts/1', {})],
      ['DELETE', (c: HttpClient) => c.delete('/api/accounts/1')],
    ] as const;

    for (const [method, send] of writes) {
      it(`hands a refused ${method} back to the page as failed, with the login box over it`, async () => {
        let failed: number | null = null;
        send(client).subscribe({ error: (e: { status: number }) => (failed = e.status) });
        http.expectOne((r) => r.method === method).flush({ detail: 'Log in first.' }, unauthorized);
        TestBed.tick();
        await settle();
        expect(failed).toBe(401);
        expect(box()).not.toBeNull();
        expect(router.url).toBe('/accounts');
        expect(auth.loggedIn()).toBe(true); // the page keeps its layout while the box is up
      });
    }

    it('tells the person in the box that a change was not saved, but not for a read', () => {
      client.get('/api/accounts').subscribe({ error: () => undefined });
      http.expectOne('/api/accounts').flush({}, unauthorized);
      TestBed.tick();
      expect(box()?.textContent).not.toContain('not saved');
      client.patch('/api/accounts/1', {}).subscribe({ error: () => undefined });
      http.expectOne('/api/accounts/1').flush({}, unauthorized);
      TestBed.tick();
      expect(box()?.textContent).toContain('A change was not saved');
    });

    it('never sends the change again, not even after a good login', async () => {
      client.patch('/api/accounts/1', { note: 'x' }).subscribe({ error: () => undefined });
      http.expectOne('/api/accounts/1').flush({}, unauthorized);
      TestBed.tick();
      login('right one');
      http.expectOne('/api/auth/login').flush({ password_set: true, logged_in: true });
      await settle();
      http.expectNone('/api/accounts/1');
      expect(box()).toBeNull();
      expect(auth.loggedIn()).toBe(true);
    });

    it('shares one box with a read that failed at the same time, and only the read is asked again', async () => {
      const got: unknown[] = [];
      client.get('/api/accounts').subscribe((v) => got.push(v));
      client.post('/api/people', {}).subscribe({ error: () => got.push('not saved') });
      http.expectOne('/api/accounts').flush({}, unauthorized);
      http.expectOne('/api/people').flush({}, unauthorized);
      TestBed.tick();
      expect(document.querySelectorAll('app-relogin-dialog').length).toBe(1);
      login('right one');
      http.expectOne('/api/auth/login').flush({ password_set: true, logged_in: true });
      await settle();
      http.expectOne('/api/accounts').flush([]);
      http.expectNone('/api/people');
      expect(got).toEqual(['not saved', []]);
    });

    it('goes to the login page on request, and the write still fails', async () => {
      let failed: number | null = null;
      client.post('/api/accounts', {}).subscribe({ error: (e: { status: number }) => (failed = e.status) });
      http.expectOne('/api/accounts').flush({}, unauthorized);
      TestBed.tick();
      (box()?.querySelector('button[type="button"]') as HTMLButtonElement).click();
      await settle();
      expect(router.url).toBe('/login?next=%2Faccounts');
      expect(auth.loggedIn()).toBe(false);
      expect(failed).toBe(401);
    });

    it('opens no box on the login screen', async () => {
      await router.navigateByUrl('/login');
      client.post('/api/accounts', {}).subscribe({ error: () => undefined });
      http.expectOne('/api/accounts').flush({}, unauthorized);
      TestBed.tick();
      expect(box()).toBeNull();
      expect(router.url).toBe('/login');
    });

    it('treats a 401 from the password change as the session ending, not as a wrong password', async () => {
      let failed: number | null = null;
      client
        .post('/api/auth/password', { current: 'a', new: 'b' })
        .subscribe({ error: (e: { status: number }) => (failed = e.status) });
      http.expectOne('/api/auth/password').flush({ detail: 'Log in first.' }, unauthorized);
      TestBed.tick();
      expect(box()?.textContent).toContain('A change was not saved');
      login('right one');
      http.expectOne('/api/auth/login').flush({ password_set: true, logged_in: true });
      await settle();
      http.expectNone('/api/auth/password');
      expect(failed).toBe(401);
    });

    it('leaves a 403 from the password change alone: a wrong current password is not a lapse', async () => {
      client.post('/api/auth/password', { current: 'a', new: 'b' }).subscribe({ error: () => undefined });
      http.expectOne('/api/auth/password').flush({ detail: 'Wrong password.' }, { status: 403, statusText: 'Forbidden' });
      TestBed.tick();
      await settle();
      expect(box()).toBeNull();
      expect(auth.loggedIn()).toBe(true);
    });
  });

  it('leaves a 401 from /api/auth/* to the login form', async () => {
    client.post('/api/auth/login', { password: 'x' }).subscribe({ error: () => undefined });
    http.expectOne('/api/auth/login').flush({ detail: 'Wrong password.' }, unauthorized);
    await settle();
    expect(router.url).toBe('/accounts');
    expect(auth.loggedIn()).toBe(true);
  });

  it('leaves a 401 from a recovery code to the form, since it means a wrong code', async () => {
    client.post('/api/auth/recovery/use', { code: 'x', new: 'y' }).subscribe({ error: () => undefined });
    http.expectOne('/api/auth/recovery/use').flush({ detail: 'Wrong recovery code.' }, unauthorized);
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
