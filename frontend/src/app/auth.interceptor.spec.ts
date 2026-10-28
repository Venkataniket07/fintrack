import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { authInterceptor } from './auth.interceptor';
import { AuthService } from './auth.service';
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

  afterEach(() => http.verify());

  it('sends a 401 from a data route to the login, with the page to come back to', async () => {
    let failed: number | null = null;
    client.get('/api/accounts').subscribe({ error: (e: { status: number }) => (failed = e.status) });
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

  it('does not redirect again when already on the login screen', async () => {
    await router.navigateByUrl('/login');
    client.get('/api/accounts').subscribe({ error: () => undefined });
    http.expectOne('/api/accounts').flush({}, unauthorized);
    await settle();
    expect(router.url).toBe('/login');
  });
});
